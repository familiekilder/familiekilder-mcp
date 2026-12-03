"""Real-browser acceptance tests for the static GitHub Pages setup page.

Exercises the shipped `pages/` files at their exact public origin
(`https://familiekilder.github.io`, mapped via `--host-resolver-rules` and
`--ip-address-space-overrides` to a local HTTPS server with a runtime
certificate trusted by `--ignore-certificate-errors-spki-list`) against the
real `familiekilder` setup CLI under `python -I`.

Every test runs in an isolated temporary home/config/cache tree, a throwaway
browser profile, and a free loopback port (never port 28417 locally). The
unmodified real-port 28417 test runs only when
`FAMILIEKILDER_TEST_REAL_SETUP_PORT=1` (CI).
"""

from __future__ import annotations

import http.server
import json
import os
import socket
import tempfile
import threading
import time
import unittest
from pathlib import Path

from familiekilder import private_lock, setup_page, setup_web
from familiekilder.private_state import atomic_write_private_json
from familiekilder_testing import headless_browser
from familiekilder_testing import hoopit as fake_hoopit
from familiekilder_testing import setup_page_harness as harness

PROJECT_ROOT = Path(__file__).resolve().parents[1]
PAGES_DIR = PROJECT_ROOT / "pages"
REAL_PORT_ENV = "FAMILIEKILDER_TEST_REAL_SETUP_PORT"


def _expected_display_root(root: Path, home: Path) -> str:
    try:
        relative = root.relative_to(home)
    except ValueError:
        return str(root)
    return "~" if relative == Path(".") else str(Path("~") / relative)


class _BrowserAcceptanceBase(unittest.TestCase):
    def setUp(self) -> None:
        self.executable = headless_browser.browser_or_skip(self)
        self.temp_dir = tempfile.TemporaryDirectory(prefix="familiekilder-pages-e2e-")
        self.addCleanup(self.temp_dir.cleanup)
        self.base = Path(self.temp_dir.name)
        self.home = self.base / "home"
        self.root = self.home / "familie-data"
        self.env = harness.isolated_environment(self.base, root=self.root)
        self._wizards: list[harness.WizardProcess] = []
        self.addCleanup(self._stop_all_wizards)

    def _track(self, wizard: harness.WizardProcess) -> harness.WizardProcess:
        self._wizards.append(wizard)
        return wizard

    def _stop_all_wizards(self) -> None:
        for wizard in reversed(self._wizards):
            try:
                wizard.stop()
            except Exception:
                pass
        self._wizards.clear()

    def _open_browser(
        self, pages_server: harness.LocalPagesServer
    ) -> headless_browser.HeadlessBrowser:
        return headless_browser.HeadlessBrowser(
            self.executable,
            extra_args=pages_server.browser_flags(),
            env=self.env,
        )

    def _load_pages(self, page: headless_browser.BrowserPage) -> None:
        page.navigate(setup_page.PAGES_URL)
        page.wait_for(
            "location.origin === "
            + json.dumps(setup_page.PAGES_ORIGIN)
            + " && document.readyState === 'complete'"
            + " && document.getElementById('check-panel') !== null"
            + " && !document.getElementById('check-panel').hidden"
            + " && document.getElementById('check-panel').dataset.state === 'idle'"
        )

    def _wait_for_remote_wizard_ready(
        self,
        page: headless_browser.BrowserPage,
        *,
        timeout: float = 15.0,
    ) -> None:
        page.wait_for(
            "location.origin === "
            + json.dumps(setup_page.PAGES_ORIGIN)
            + " && document.readyState === 'complete'"
            + " && document.getElementById('connect-view')?.hidden === true"
            + " && document.getElementById('wizard-view')?.hidden === false"
            + " && document.getElementById('local-label')?.hidden === false"
            + " && !!document.getElementById('data-root')"
            + " && document.getElementById('data-root').textContent.startsWith('Datamappe: ')"
            + " && document.querySelectorAll('#services article.service').length > 0",
            timeout=timeout,
        )

    def _wait_for_wizard_ready(
        self,
        page: headless_browser.BrowserPage,
        expected_origin: str,
        *,
        timeout: float = 15.0,
    ) -> None:
        page.wait_for(
            "location.origin === "
            + json.dumps(expected_origin)
            + " && document.readyState === 'complete'"
            + " && !!document.getElementById('data-root')"
            + " && document.getElementById('data-root').textContent.startsWith('Datamappe: ')"
            + " && document.querySelectorAll('#services article.service').length > 0",
            timeout=timeout,
        )

    def _hoopit_status(self, page: headless_browser.BrowserPage) -> str | None:
        return page.evaluate(
            """(() => {
              for (const card of document.querySelectorAll('#services article.service')) {
                const heading = card.querySelector('h2');
                if (heading && heading.textContent.trim() === 'Hoopit') {
                  const status = card.querySelector('.status');
                  return status ? status.textContent.trim() : null;
                }
              }
              return null;
            })()"""
        )

    def _assert_lna_control_blocks(
        self,
        page: headless_browser.BrowserPage,
        status_log: Path,
        *,
        local_port: int,
    ) -> None:
        """Step 0: prove Local Network Access blocks loopback fetch before permission is granted."""

        self._load_pages(page)
        # Clear any startup probes from the CLI itself before clicking.
        before_origin_hits = [
            entry
            for entry in harness.read_status_log(status_log)
            if entry.get("origin") == setup_page.PAGES_ORIGIN
        ]
        self.assertEqual(before_origin_hits, [])

        # Confirm the wizard really is up on loopback before testing the browser block.
        harness.wait_for_status(local_port)

        page.click("#check-button")
        state = page.wait_for(
            "(() => {"
            "  if (document.getElementById('wizard-view')?.hidden === false) return 'wizard';"
            "  const s = document.getElementById('check-panel').dataset.state;"
            "  return (s === 'no-contact' || s === 'connected') ? s : null;"
            "})()"
        )
        origin_hits = [
            entry
            for entry in harness.read_status_log(status_log)
            if entry.get("origin") == setup_page.PAGES_ORIGIN
        ]
        if state != "no-contact" or origin_hits:
            self.fail(
                "Local Network Access did not block loopback fetch without permission: "
                f"page state={state!r}, server received {len(origin_hits)} request(s) "
                f"from {setup_page.PAGES_ORIGIN}"
            )


class SetupPageBrowserAcceptanceTests(_BrowserAcceptanceBase):
    def test_full_reopen_lifecycle_in_real_browser(self) -> None:
        """Steps 0-4: LNA control, remote wizard on Pages, save settings, hard-kill, reconnect, close."""

        local_port = harness.free_port()
        local_origin = f"http://127.0.0.1:{local_port}"
        browser_log = self.base / "opened-urls.txt"
        status_log = self.base / "status-hits.jsonl"
        expected_footer = f"Datamappe: {_expected_display_root(self.root, self.home)}"

        with harness.LocalPagesServer(PAGES_DIR, local_port=local_port) as pages_server:
            # Step 1a: start the real CLI without --port; verify captured URL is PAGES_URL.
            wizard1 = self._track(
                harness.spawn_cli_wizard(
                    self.root,
                    self.env,
                    setup_port=local_port,
                    browser_log=browser_log,
                    status_log=status_log,
                    fake_hoopit=True,
                )
            )
            bound_port = wizard1.wait_for_port()
            self.assertEqual(bound_port, local_port)
            harness.wait_for_status(local_port)
            opened_url = harness.wait_for_browser_url(browser_log)
            self.assertEqual(opened_url, setup_page.PAGES_URL)

            with self._open_browser(pages_server) as browser:
                pages_page = browser.page
                pages_target_id = pages_page.target_id

                # Step 0: control — LNA blocks fetch while the wizard is up and gets 0 hits.
                self._assert_lna_control_blocks(pages_page, status_log, local_port=local_port)

                # Step 1b: reload to fresh idle state, grant permission, click -> wizard renders
                # directly on the remote Pages origin in the SAME tab (no second tab opened).
                pages_page.reload()
                pages_page.wait_for(
                    "document.readyState === 'complete'"
                    " && document.getElementById('check-panel')?.dataset.state === 'idle'"
                    " && document.getElementById('check-button')?.textContent.trim() === 'Koble til'"
                )
                self.assertEqual(pages_page.target_id, pages_target_id)

                known_targets = browser.target_ids()
                browser.set_loopback_permission(setup_page.PAGES_ORIGIN, "granted")
                pages_page.click("#check-button")
                self._wait_for_remote_wizard_ready(pages_page)
                self.assertEqual(pages_page.target_id, pages_target_id)
                self.assertEqual(browser.target_ids(), known_targets)
                self.assertEqual(
                    pages_page.evaluate("document.getElementById('data-root').textContent.trim()"),
                    expected_footer,
                )

                # Step 2: save login browser choice, Codex connection, and fictional Hoopit token
                # directly from https://familiekilder.github.io/familiekilder-mcp/oppsett/.
                selectable_browsers: list[str] = pages_page.wait_for(
                    "(() => {"
                    "  const opts = Array.from(document.getElementById('login-browser').options)"
                    "    .map((o) => o.value).filter((v) => v && v !== 'auto');"
                    "  return opts.length > 0 ? opts : null;"
                    "})()"
                )
                chosen_browser = selectable_browsers[0]
                pages_page.select_option("#login-browser", chosen_browser)
                pages_page.wait_for(
                    "document.getElementById('login-browser').value === "
                    + json.dumps(chosen_browser)
                )
                browser_choice_file = self.root / ".private" / "login-browser.json"
                deadline = time.monotonic() + 10.0
                while time.monotonic() < deadline and not browser_choice_file.exists():
                    time.sleep(0.05)
                self.assertTrue(browser_choice_file.exists(), "login-browser.json was not written")

                # Connect fictional Hoopit token through the token dialog on the remote page.
                pages_page.click_text("#services article.service button", "Legg inn token")
                pages_page.wait_for("document.getElementById('token-dialog').open === true")
                pages_page.fill("#token", fake_hoopit.TOKEN)
                pages_page.click("#token-submit")
                pages_page.wait_for("document.getElementById('token-dialog').open === false")
                pages_page.wait_for(
                    """(() => {
                      for (const card of document.querySelectorAll('#services article.service')) {
                        const h = card.querySelector('h2');
                        if (h && h.textContent.trim() === 'Hoopit') {
                          const s = card.querySelector('.status');
                          return s && s.textContent.trim() === 'Koblet til';
                        }
                      }
                      return false;
                    })()"""
                )
                self.assertEqual(self._hoopit_status(pages_page), "Koblet til")

                # Step 2 shows detected AI apps without auto-installing; connect and remove are explicit.
                (self.home / ".claude").mkdir(exist_ok=True)
                pages_page.click('button.step[data-step="2"]')
                pages_page.wait_for("!document.getElementById('step-2').hidden")
                pages_page.wait_for(
                    "document.querySelector('[data-client-card=\"claude-code\"]').dataset.detected === 'true'"
                    " && document.getElementById('claude-code-detected-label').textContent.trim() === 'Funnet'"
                    " && document.getElementById('claude-code-status').textContent.trim() === 'Ikke koblet til'"
                )
                # Detected app is NOT registered automatically; undetected apps show red dot and no action button.
                self.assertFalse((self.home / ".claude.json").exists())
                self.assertFalse((self.home / "Library").exists())
                self.assertEqual(
                    pages_page.evaluate(
                        "document.querySelector('[data-client-card=\"codex\"]').dataset.detected"
                    ),
                    "false",
                )
                self.assertEqual(
                    pages_page.evaluate(
                        "document.getElementById('codex-detected-label').textContent.trim()"
                    ),
                    "Ikke funnet",
                )
                self.assertTrue(
                    pages_page.evaluate("document.querySelector('button.connect[data-client=\"codex\"]').hidden")
                )
                self.assertTrue(
                    pages_page.evaluate(
                        "document.querySelector('button.disconnect[data-client-remove=\"codex\"]').hidden"
                    )
                )

                # Explicit connect on detected Claude Code writes ~/.claude.json and reveals "Koble fra".
                pages_page.click('button.connect[data-client="claude-code"]')
                pages_page.wait_for(
                    "document.getElementById('claude-code-status').textContent.trim() === 'Koblet til'"
                    " && !document.querySelector('button.disconnect[data-client-remove=\"claude-code\"]').hidden"
                )
                self.assertTrue((self.home / ".claude.json").is_file())
                self.assertIn(
                    "familiekilder-mcp",
                    json.loads((self.home / ".claude.json").read_text(encoding="utf-8"))["mcpServers"],
                )

                # Explicit remove from the remote wizard uninstalls familiekilder-mcp from ~/.claude.json.
                pages_page.click('button.disconnect[data-client-remove="claude-code"]')
                pages_page.wait_for(
                    "document.getElementById('claude-code-status').textContent.trim() === 'Ikke koblet til'"
                    " && document.querySelector('button.disconnect[data-client-remove=\"claude-code\"]').hidden"
                    " && !document.querySelector('button.connect[data-client=\"claude-code\"]').hidden"
                )
                self.assertNotIn(
                    "familiekilder-mcp",
                    json.loads((self.home / ".claude.json").read_text(encoding="utf-8")).get("mcpServers", {}),
                )

                # When Codex appears on disk, polling turns its indicator green and enables "Koble til".
                (self.home / ".codex").mkdir(exist_ok=True)
                pages_page.wait_for(
                    "document.querySelector('[data-client-card=\"codex\"]').dataset.detected === 'true'"
                    " && !document.querySelector('button.connect[data-client=\"codex\"]').hidden"
                )
                pages_page.click('button.connect[data-client="codex"]')
                pages_page.wait_for(
                    "document.getElementById('codex-status').textContent.trim() === 'Koblet til'"
                    " && !document.querySelector('button.disconnect[data-client-remove=\"codex\"]').hidden"
                )
                self.assertTrue((self.home / ".codex" / "config.toml").is_file())

                # Step 3: hard-kill the wizard process itself.
                wizard1.kill()

                # The SAME remote tab detects disconnect and switches seamlessly to connect-view.
                pages_page.wait_for(
                    "document.getElementById('wizard-view').hidden === true"
                    " && document.getElementById('connect-view').hidden === false"
                    " && document.getElementById('check-panel').dataset.state === 'no-contact'"
                )
                self.assertIn(
                    "Får ikke kontakt",
                    pages_page.evaluate("document.getElementById('status-title').textContent"),
                )
                self.assertTrue(
                    pages_page.evaluate("document.getElementById('status-denied').hidden")
                )

                # Reloading while permission is granted auto-checks and lands in no-contact with help visible.
                pages_page.reload()
                pages_page.wait_for(
                    "document.readyState === 'complete'"
                    " && document.getElementById('connect-view')?.hidden === false"
                    " && document.getElementById('check-panel')?.dataset.state === 'no-contact'"
                )
                self.assertEqual(pages_page.target_id, pages_target_id)
                visible_help = pages_page.evaluate(
                    """(() => {
                      const installUnix = document.getElementById('install-command-unix');
                      const installWin = document.getElementById('install-command-windows');
                      const link = document.getElementById('direct-link');
                      const isVisible = (el) => {
                        if (!el || el.hidden) return false;
                        const rect = el.getBoundingClientRect();
                        return rect.width > 0 && rect.height > 0;
                      };
                      const activeInstall = isVisible(installWin) ? installWin : installUnix;
                      return {
                        installVisible: isVisible(activeInstall),
                        installText: activeInstall ? activeInstall.textContent.trim() : '',
                        linkVisible: isVisible(link),
                        linkHref: link ? link.href : '',
                        linkText: link ? link.textContent.trim() : '',
                      };
                    })()"""
                )
                self.assertTrue(visible_help["installVisible"])
                self.assertIn("familiekilder.github.io/familiekilder-mcp/install.", visible_help["installText"])
                self.assertTrue(visible_help["linkVisible"])
                self.assertEqual(visible_help["linkHref"], f"{local_origin}/")
                self.assertEqual(visible_help["linkText"], "Åpne veiviseren direkte")

                # Expanding the secondary AI-agent section reveals the reopen prompt.
                pages_page.click("#agent-details summary")
                agent_help = pages_page.evaluate(
                    """(() => {
                      const msg = document.getElementById('agent-message');
                      const rect = msg ? msg.getBoundingClientRect() : null;
                      return {
                        visible: Boolean(rect && rect.width > 0 && rect.height > 0),
                        text: msg ? msg.textContent : '',
                      };
                    })()"""
                )
                self.assertTrue(agent_help["visible"])
                self.assertIn("setup --no-open", agent_help["text"])

                # Step 4: start the same installation again with --no-open; nothing opened.
                previous_browser_opens = len(
                    [
                        line
                        for line in browser_log.read_text(encoding="utf-8").splitlines()
                        if line.strip()
                    ]
                )
                wizard2 = self._track(
                    harness.spawn_cli_wizard(
                        self.root,
                        self.env,
                        cli_args=("--no-open",),
                        setup_port=local_port,
                        browser_log=browser_log,
                        status_log=status_log,
                        fake_hoopit=True,
                    )
                )
                self.assertEqual(wizard2.wait_for_port(), local_port)
                harness.wait_for_status(local_port)
                current_browser_opens = len(
                    [
                        line
                        for line in browser_log.read_text(encoding="utf-8").splitlines()
                        if line.strip()
                    ]
                )
                self.assertEqual(
                    current_browser_opens,
                    previous_browser_opens,
                    "--no-open must not call webbrowser.open",
                )

                # The SAME open tab automatically detects the restarted wizard, flips to green
                # contact with "Neste", and clicking "Neste" opens the wizard with saved state.
                self.assertEqual(pages_page.target_id, pages_target_id)
                pages_page.wait_for(
                    "document.getElementById('connect-view').hidden === false"
                    " && document.getElementById('wizard-view').hidden === true"
                    " && document.getElementById('check-panel').dataset.state === 'contact'"
                    " && document.getElementById('check-button').textContent.trim() === 'Neste'",
                    timeout=10.0,
                )
                self.assertIn(
                    "Koblet til veiviseren",
                    pages_page.evaluate("document.getElementById('status-title').textContent"),
                )
                wizard2.wait_for_stdout("Koblet til oppsettssiden i nettleseren.")
                pages_page.click("#check-button")
                self._wait_for_remote_wizard_ready(pages_page)
                self.assertEqual(pages_page.target_id, pages_target_id)

                self.assertEqual(self._hoopit_status(pages_page), "Koblet til")
                self.assertEqual(
                    pages_page.evaluate("document.getElementById('login-browser').value"),
                    chosen_browser,
                )
                self.assertEqual(
                    pages_page.evaluate("document.getElementById('data-root').textContent.trim()"),
                    expected_footer,
                )
                pages_page.click('button.step[data-step="2"]')
                pages_page.wait_for("!document.getElementById('step-2').hidden")
                self.assertEqual(
                    pages_page.evaluate(
                        "document.getElementById('codex-status').textContent.trim()"
                    ),
                    "Koblet til",
                )
                self.assertFalse(
                    pages_page.evaluate(
                        "document.querySelector('button.disconnect[data-client-remove=\"codex\"]').hidden"
                    )
                )

                # Reloading while permission is granted and wizard is running auto-connects with 0 clicks.
                pages_page.reload()
                self._wait_for_remote_wizard_ready(pages_page)
                self.assertEqual(self._hoopit_status(pages_page), "Koblet til")

                # Clicking "Avslutt" shuts down the wizard cleanly and shows closed-view.
                pages_page.click("#close")
                pages_page.wait_for(
                    "document.getElementById('closed-view').hidden === false"
                    " && document.getElementById('wizard-view').hidden === true"
                )
                self.assertEqual(wizard2.process.wait(timeout=10), 0)
                pages_page.click("#reopen-button")
                pages_page.wait_for(
                    "document.getElementById('connect-view').hidden === false"
                    " && document.getElementById('closed-view').hidden === true"
                    " && document.getElementById('check-panel').dataset.state === 'idle'"
                )

    def test_permission_denied_shows_note_and_direct_link_still_opens_wizard(self) -> None:
        local_port = harness.free_port()
        local_origin = f"http://127.0.0.1:{local_port}"
        expected_footer = f"Datamappe: {_expected_display_root(self.root, self.home)}"

        wizard = self._track(
            harness.spawn_cli_wizard(
                self.root,
                self.env,
                cli_args=("--no-open",),
                setup_port=local_port,
            )
        )
        self.assertEqual(wizard.wait_for_port(), local_port)
        harness.wait_for_status(local_port)

        with harness.LocalPagesServer(PAGES_DIR, local_port=local_port) as pages_server:
            with self._open_browser(pages_server) as browser:
                pages_page = browser.page
                self._load_pages(pages_page)
                browser.set_loopback_permission(setup_page.PAGES_ORIGIN, "denied")

                pages_page.click("#check-button")
                pages_page.wait_for(
                    "document.getElementById('check-panel').dataset.state === 'no-contact'"
                )
                self.assertFalse(
                    pages_page.evaluate("document.getElementById('status-denied').hidden")
                )
                self.assertIn(
                    "blokkert",
                    pages_page.evaluate("document.getElementById('status-denied').textContent"),
                )
                # Blocked local access offers the direct link and alternate-address note in the card.
                self.assertFalse(
                    pages_page.evaluate("document.getElementById('continue-link').hidden")
                )
                self.assertFalse(
                    pages_page.evaluate("document.getElementById('other-address-note').hidden")
                )

                # Card link still opens the wizard even when loopback permission is denied.
                known_targets = browser.target_ids()
                pages_page.click("#continue-link")
                wizard_page = browser.wait_for_new_page(
                    known_targets, url_prefix=f"{local_origin}/"
                )
                self._wait_for_wizard_ready(wizard_page, local_origin)
                self.assertEqual(
                    wizard_page.evaluate("document.getElementById('data-root').textContent.trim()"),
                    expected_footer,
                )

    def test_foreign_http_server_on_port_shows_no_contact_and_wizard_falls_back(self) -> None:
        local_port = harness.free_port()
        browser_log = self.base / "foreign-opened-urls.txt"

        class ForeignHandler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                body = b'{"status":"foreign-service"}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", setup_page.PAGES_ORIGIN)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_args: object) -> None:
                pass

        class ForeignServer(http.server.ThreadingHTTPServer):
            allow_reuse_address = False

            def server_bind(self) -> None:
                if os.name == "nt":
                    exclusive = getattr(socket, "SO_EXCLUSIVEADDRUSE", None)
                    if exclusive is not None:
                        self.socket.setsockopt(socket.SOL_SOCKET, exclusive, 1)
                super().server_bind()

        foreign = ForeignServer(("127.0.0.1", local_port), ForeignHandler)
        foreign_thread = threading.Thread(target=foreign.serve_forever, daemon=True)
        foreign_thread.start()
        self.addCleanup(foreign_thread.join, 5)
        self.addCleanup(foreign.server_close)
        self.addCleanup(foreign.shutdown)

        # Start wizard without --port: falls back to a free port, prints it, opens local URL directly.
        wizard = self._track(
            harness.spawn_cli_wizard(
                self.root,
                self.env,
                setup_port=local_port,
                browser_log=browser_log,
            )
        )
        fallback_port = wizard.wait_for_port(timeout=20.0)
        self.assertNotEqual(fallback_port, local_port)
        fallback_origin = f"http://127.0.0.1:{fallback_port}"
        harness.wait_for_status(fallback_port)
        opened_url = harness.wait_for_browser_url(browser_log)
        self.assertEqual(opened_url, fallback_origin)
        self.assertIn(fallback_origin, wizard.stdout_text)
        self.assertIn(f"Port {local_port} er opptatt", wizard.stdout_text)

        with harness.LocalPagesServer(PAGES_DIR, local_port=local_port) as pages_server:
            with self._open_browser(pages_server) as browser:
                pages_page = browser.page
                self._load_pages(pages_page)
                browser.set_loopback_permission(setup_page.PAGES_ORIGIN, "granted")

                pages_page.click("#check-button")
                pages_page.wait_for(
                    "document.getElementById('check-panel').dataset.state === 'no-contact'"
                )
                self.assertTrue(
                    pages_page.evaluate("document.getElementById('continue-link').hidden")
                )
                self.assertTrue(
                    pages_page.evaluate("document.getElementById('status-denied').hidden")
                )

                # Confirm the fallback local address really serves the wizard.
                fallback_page = browser.new_page(f"{fallback_origin}/")
                self._wait_for_wizard_ready(fallback_page, fallback_origin)

    def test_unresponsive_listener_times_out_after_five_seconds(self) -> None:
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind(("127.0.0.1", 0))
        listener.listen(5)
        listener.settimeout(0.5)
        local_port = int(listener.getsockname()[1])

        stop_event = threading.Event()
        accepted: list[socket.socket] = []

        def accept_and_hang() -> None:
            while not stop_event.is_set():
                try:
                    conn, _ = listener.accept()
                except TimeoutError:
                    continue
                except OSError:
                    break
                accepted.append(conn)

        thread = threading.Thread(target=accept_and_hang, daemon=True)
        thread.start()

        def cleanup_listener() -> None:
            stop_event.set()
            listener.close()
            for conn in accepted:
                try:
                    conn.close()
                except OSError:
                    pass
            thread.join(timeout=5)

        self.addCleanup(cleanup_listener)

        with harness.LocalPagesServer(PAGES_DIR, local_port=local_port) as pages_server:
            with self._open_browser(pages_server) as browser:
                pages_page = browser.page
                self._load_pages(pages_page)
                browser.set_loopback_permission(setup_page.PAGES_ORIGIN, "granted")

                started = time.monotonic()
                pages_page.click("#check-button")
                pages_page.wait_for(
                    "document.getElementById('check-panel').dataset.state === 'checking'"
                )
                pages_page.wait_for(
                    "document.getElementById('check-panel').dataset.state === 'no-contact'",
                    timeout=12.0,
                )
                elapsed = time.monotonic() - started
                self.assertGreaterEqual(elapsed, 4.5)
                self.assertLess(elapsed, 11.0)
                self.assertIn(
                    "Får ikke kontakt",
                    pages_page.evaluate("document.getElementById('status-title').textContent"),
                )
                self.assertTrue(
                    pages_page.evaluate("document.getElementById('status-denied').hidden")
                )

    def test_second_root_falls_back_and_page_shows_other_address_note(self) -> None:
        local_port = harness.free_port()
        root_a = self.home / "profil-a"
        root_b = self.home / "profil-b"
        status_log_a = self.base / "root-a-status.jsonl"
        root_b_browser_log = self.base / "root-b-opened-urls.txt"

        # Root A holds the fixed port.
        wizard_a = self._track(
            harness.spawn_cli_wizard(
                root_a,
                self.env,
                cli_args=("--no-open",),
                setup_port=local_port,
                status_log=status_log_a,
            )
        )
        self.assertEqual(wizard_a.wait_for_port(), local_port)
        harness.wait_for_status(local_port)

        # Give Root B a stale marker pointing to Root A's port and hold Root B's setup lock
        # until Root B probes Root A's /status with its stale X-Setup-Instance. If the
        # server's instance check were bypassed, Root B would wrongly reuse Root A.
        root_b.mkdir(parents=True, exist_ok=True)
        atomic_write_private_json(
            setup_web.marker_path(root_b),
            {
                "port": local_port,
                "instance": "stale-root-b-instance-id",
                "protocol": setup_page.STATUS_PROTOCOL,
                "code_sha256": setup_web._code_fingerprint(),
            },
        )
        lock_acquired = threading.Event()
        release_lock = threading.Event()

        def hold_root_b_lock_until_probed() -> None:
            with private_lock.private_named_lock(root_b, "setup", wait=False):
                lock_acquired.set()
                release_lock.wait(timeout=10.0)

        lock_thread = threading.Thread(target=hold_root_b_lock_until_probed, daemon=True)
        lock_thread.start()
        self.addCleanup(lock_thread.join, 5)
        self.addCleanup(release_lock.set)
        self.assertTrue(lock_acquired.wait(timeout=5.0))

        prior_instance_probes = sum(
            1 for entry in harness.read_status_log(status_log_a) if entry.get("instance")
        )
        wizard_b = self._track(
            harness.spawn_cli_wizard(
                root_b,
                self.env,
                setup_port=local_port,
                browser_log=root_b_browser_log,
            )
        )
        probe_deadline = time.monotonic() + 10.0
        while time.monotonic() < probe_deadline:
            current_probes = sum(
                1 for entry in harness.read_status_log(status_log_a) if entry.get("instance")
            )
            if current_probes > prior_instance_probes or wizard_b.process.poll() is not None:
                break
            time.sleep(0.05)
        release_lock.set()
        lock_thread.join(timeout=5)
        self.assertGreater(
            sum(1 for entry in harness.read_status_log(status_log_a) if entry.get("instance")),
            prior_instance_probes,
            "Root B never probed Root A with its stale X-Setup-Instance",
        )

        port_b = wizard_b.wait_for_port(timeout=20.0)
        self.assertNotEqual(port_b, local_port)
        origin_b = f"http://127.0.0.1:{port_b}"
        harness.wait_for_status(port_b)
        self.assertEqual(harness.wait_for_browser_url(root_b_browser_log), origin_b)
        self.assertIn(f"Port {local_port} er opptatt", wizard_b.stdout_text)

        with harness.LocalPagesServer(PAGES_DIR, local_port=local_port) as pages_server:
            with self._open_browser(pages_server) as browser:
                pages_page = browser.page
                self._load_pages(pages_page)
                browser.set_loopback_permission(setup_page.PAGES_ORIGIN, "granted")

                pages_page.click("#check-button")
                self._wait_for_remote_wizard_ready(pages_page)
                self.assertEqual(
                    pages_page.evaluate("document.getElementById('data-root').textContent.trim()"),
                    f"Datamappe: {_expected_display_root(root_a, self.home)}",
                )

                # Root B's fallback URL reaches Root B directly.
                page_b = browser.new_page(f"{origin_b}/")
                self._wait_for_wizard_ready(page_b, origin_b)
                self.assertEqual(
                    page_b.evaluate("document.getElementById('data-root').textContent.trim()"),
                    f"Datamappe: {_expected_display_root(root_b, self.home)}",
                )

    def test_cross_site_page_cannot_read_status_or_wizard_or_frame_wizard(self) -> None:
        local_port = harness.free_port()
        local_origin = f"http://127.0.0.1:{local_port}"
        status_log = self.base / "cross-site-status.jsonl"

        wizard = self._track(
            harness.spawn_cli_wizard(
                self.root,
                self.env,
                cli_args=("--no-open",),
                setup_port=local_port,
                status_log=status_log,
            )
        )
        self.assertEqual(wizard.wait_for_port(), local_port)
        harness.wait_for_status(local_port)

        with harness.LocalPagesServer(PAGES_DIR, local_port=local_port) as pages_server:
            with self._open_browser(pages_server) as browser:
                cross_page = browser.page
                cross_page.navigate(harness.CROSS_SITE_URL)
                cross_page.wait_for(
                    "location.origin === "
                    + json.dumps(harness.CROSS_SITE_ORIGIN)
                    + " && document.readyState === 'complete'"
                )
                # Grant loopback permission to the foreign public origin so fetch actually reaches
                # the wizard and proves the wizard's Origin/CORS/guard rules block reading.
                browser.set_loopback_permission(harness.CROSS_SITE_ORIGIN, "granted")

                for path in ("/status", "/", "/api/state"):
                    with self.subTest(path=path):
                        outcome = cross_page.evaluate(
                            f"""(async () => {{
                              try {{
                                const response = await fetch({json.dumps(local_origin + path)}, {{
                                  credentials: 'omit',
                                  cache: 'no-store',
                                }});
                                const text = await response.text();
                                return {{ ok: true, status: response.status, len: text.length }};
                              }} catch (error) {{
                                return {{ ok: false, name: error.name, message: String(error) }};
                              }}
                            }})()""",
                            await_promise=True,
                        )
                        self.assertFalse(
                            outcome["ok"], f"Cross-site fetch to {path} succeeded: {outcome}"
                        )

                # Foreign origin also cannot obtain a session token via POST /api/session.
                session_outcome = cross_page.evaluate(
                    f"""(async () => {{
                      try {{
                        const response = await fetch({json.dumps(local_origin + setup_page.SESSION_PATH)}, {{
                          method: 'POST',
                          credentials: 'omit',
                          cache: 'no-store',
                          headers: {{ 'Content-Type': 'application/json' }},
                          body: '{{}}',
                        }});
                        const text = await response.text();
                        return {{ ok: true, status: response.status, len: text.length }};
                      }} catch (error) {{
                        return {{ ok: false, name: error.name, message: String(error) }};
                      }}
                    }})()""",
                    await_promise=True,
                )
                self.assertFalse(
                    session_outcome["ok"],
                    f"Cross-site POST /api/session succeeded: {session_outcome}",
                )

                # Confirm /status really saw the foreign Origin and rejected it rather than LNA hiding it.
                foreign_hits = [
                    entry
                    for entry in harness.read_status_log(status_log)
                    if entry.get("origin") == harness.CROSS_SITE_ORIGIN
                ]
                self.assertGreaterEqual(len(foreign_hits), 1)

                # Attempt to frame the wizard in an <iframe>; must be blocked.
                cross_page.evaluate(
                    f"""(() => {{
                      window.__iframeLoaded = false;
                      const frame = document.createElement('iframe');
                      frame.id = 'attack-frame';
                      frame.src = {json.dumps(local_origin + '/')};
                      frame.addEventListener('load', () => {{ window.__iframeLoaded = true; }});
                      document.body.appendChild(frame);
                      return true;
                    }})()"""
                )
                cross_page.wait_for("window.__iframeLoaded === true", timeout=10.0)

                # Cross-origin iframes run as out-of-process iframe targets under Site Isolation.
                iframe_targets = browser.iframe_targets(cross_page.target_id)
                if iframe_targets:
                    iframe_page = browser.attach(str(iframe_targets[0]["targetId"]))
                    child = iframe_page.frame_tree()["frameTree"]["frame"]
                    self.assertNotEqual(child.get("url"), f"{local_origin}/")
                    self.assertEqual(child.get("unreachableUrl"), f"{local_origin}/")
                    self.assertIsNone(
                        iframe_page.evaluate("document.querySelector('meta[name=\"setup-token\"]')")
                    )
                else:
                    tree = cross_page.frame_tree()["frameTree"]
                    child_frames = tree.get("childFrames") or []
                    self.assertEqual(len(child_frames), 1)
                    child = child_frames[0]["frame"]
                    self.assertNotEqual(child.get("url"), f"{local_origin}/")
                    self.assertEqual(child.get("unreachableUrl"), f"{local_origin}/")

                # Attempt to frame the remote Pages setup page in an <iframe> (even with loopback
                # permission granted to PAGES_ORIGIN); the embedded page must stay completely inert.
                browser.set_loopback_permission(setup_page.PAGES_ORIGIN, "granted")
                pages_hits_before = [
                    entry
                    for entry in harness.read_status_log(status_log)
                    if entry.get("origin") == setup_page.PAGES_ORIGIN
                ]
                self.assertEqual(pages_hits_before, [])
                cross_page.evaluate(
                    f"""(() => {{
                      window.__pagesFrameLoaded = false;
                      const frame = document.createElement('iframe');
                      frame.id = 'pages-attack-frame';
                      frame.src = {json.dumps(setup_page.PAGES_URL)};
                      frame.addEventListener('load', () => {{ window.__pagesFrameLoaded = true; }});
                      document.body.appendChild(frame);
                      return true;
                    }})()"""
                )
                cross_page.wait_for("window.__pagesFrameLoaded === true", timeout=10.0)
                pages_frame_targets = [
                    target
                    for target in browser.iframe_targets(cross_page.target_id)
                    if str(target.get("url", "")).startswith(setup_page.PAGES_URL)
                ]
                self.assertEqual(len(pages_frame_targets), 1)
                embedded_pages = browser.attach(str(pages_frame_targets[0]["targetId"]))
                embedded_pages.wait_for(
                    "document.readyState === 'complete'"
                    " && document.getElementById('check-panel')?.dataset.state === 'embedded'"
                )
                self.assertTrue(
                    embedded_pages.evaluate("document.getElementById('wizard-view').hidden")
                )
                self.assertTrue(
                    embedded_pages.evaluate("document.getElementById('check-button').hidden")
                )
                # Allow any async init/auto-connect microtasks to settle and verify 0 loopback hits.
                time.sleep(0.3)
                pages_hits_after = [
                    entry
                    for entry in harness.read_status_log(status_log)
                    if entry.get("origin") == setup_page.PAGES_ORIGIN
                ]
                self.assertEqual(pages_hits_after, [])

    def test_profile_switch_on_fixed_port_closes_open_credential_dialog(self) -> None:
        local_port = harness.free_port()
        root_a = self.home / "profil-a"
        root_b = self.home / "profil-b"
        footer_a = f"Datamappe: {_expected_display_root(root_a, self.home)}"
        footer_b = f"Datamappe: {_expected_display_root(root_b, self.home)}"

        wizard_a = self._track(
            harness.spawn_cli_wizard(
                root_a,
                self.env,
                cli_args=("--no-open",),
                setup_port=local_port,
                fake_hoopit=True,
            )
        )
        self.assertEqual(wizard_a.wait_for_port(), local_port)
        harness.wait_for_status(local_port)

        with harness.LocalPagesServer(PAGES_DIR, local_port=local_port) as pages_server:
            with self._open_browser(pages_server) as browser:
                pages_page = browser.page
                self._load_pages(pages_page)
                browser.set_loopback_permission(setup_page.PAGES_ORIGIN, "granted")
                pages_page.click("#check-button")
                self._wait_for_remote_wizard_ready(pages_page)
                self.assertEqual(
                    pages_page.evaluate("document.getElementById('data-root').textContent.trim()"),
                    footer_a,
                )

                # Store a Hoopit token in Profile A so "Bytt token" becomes available.
                pages_page.click_text("#services article.service button", "Legg inn token")
                pages_page.wait_for("document.getElementById('token-dialog').open === true")
                pages_page.fill("#token", fake_hoopit.TOKEN)
                pages_page.click("#token-submit")
                pages_page.wait_for("document.getElementById('token-dialog').open === false")
                pages_page.wait_for(
                    """(() => {
                      for (const card of document.querySelectorAll('#services article.service')) {
                        const h = card.querySelector('h2');
                        if (h && h.textContent.trim() === 'Hoopit') {
                          const s = card.querySelector('.status');
                          return s && s.textContent.trim() === 'Koblet til';
                        }
                      }
                      return false;
                    })()"""
                )

                # Open "Bytt token" in Profile A, type a token, and tick the replace confirmation.
                pages_page.click_text("#services article.service button", "Bytt token")
                pages_page.wait_for("document.getElementById('token-dialog').open === true")
                pages_page.fill("#token", "profile-a-replacement-token")
                pages_page.click("#token-replace")
                self.assertTrue(
                    pages_page.evaluate("document.getElementById('token-replace').checked")
                )

                # Profile B takes over the fixed port while Profile A's dialog is still open.
                wizard_a.kill()
                wizard_b = self._track(
                    harness.spawn_cli_wizard(
                        root_b,
                        self.env,
                        cli_args=("--no-open",),
                        setup_port=local_port,
                        fake_hoopit=True,
                    )
                )
                self.assertEqual(wizard_b.wait_for_port(), local_port)
                harness.wait_for_status(local_port)

                # Wait for either automatic 403 reconnect OR disconnect + manual retry if a poll
                # landed in the brief gap between kill() and wizard_b binding.
                outcome = pages_page.wait_for(
                    "(() => {"
                    "  if (document.getElementById('wizard-view').hidden === false"
                    "      && document.getElementById('data-root').textContent.trim() === "
                    + json.dumps(footer_b)
                    + ") return 'switched';"
                    "  const st = document.getElementById('check-panel').dataset.state;"
                    "  if (document.getElementById('connect-view').hidden === false"
                    "      && (st === 'no-contact' || st === 'contact'))"
                    "    return 'disconnected';"
                    "  return null;"
                    "})()",
                    timeout=15.0,
                )
                # In BOTH cases, Profile A's credential dialog MUST already be closed and wiped.
                self.assertFalse(
                    pages_page.evaluate("document.getElementById('token-dialog').open")
                )
                self.assertEqual(
                    pages_page.evaluate("document.getElementById('token').value"), ""
                )
                self.assertFalse(
                    pages_page.evaluate("document.getElementById('token-replace').checked")
                )
                if outcome == "disconnected":
                    pages_page.click("#check-button")
                    self._wait_for_remote_wizard_ready(pages_page)
                else:
                    self.assertFalse(
                        pages_page.evaluate("document.getElementById('info').hidden")
                    )
                    self.assertIn(
                        "startet på nytt",
                        pages_page.evaluate("document.getElementById('info').textContent"),
                    )

                self.assertEqual(
                    pages_page.evaluate("document.getElementById('data-root').textContent.trim()"),
                    footer_b,
                )
                self.assertEqual(self._hoopit_status(pages_page), "Ikke koblet til")

    def test_existing_tab_reconnects_without_opening_new_browser_window(self) -> None:
        """Fresh permission profile -> follow displayed steps -> start CLI without --no-open -> no new tab."""

        local_port = harness.free_port()
        browser_log = self.base / "no-new-tab-opened-urls.txt"
        opener_done_log = self.base / "opener-done.txt"

        with harness.LocalPagesServer(PAGES_DIR, local_port=local_port) as pages_server:
            with self._open_browser(pages_server) as browser:
                pages_page = browser.page
                pages_target_id = pages_page.target_id
                # Start on a fresh browser profile where localhost permission is NOT pre-granted.
                self._load_pages(pages_page)
                self.assertEqual(
                    pages_page.evaluate("document.getElementById('check-panel').dataset.state"),
                    "idle",
                )
                install_lead = pages_page.evaluate(
                    "document.querySelector('#install-section .card-lead').textContent"
                )
                self.assertIn("Koble til", install_lead)
                self.assertIn("Tillat", install_lead)

                # Step 1 (displayed flow): click "Koble til" and grant localhost access
                # while the local wizard is not running yet -> enters no-contact and arms polling.
                pages_page.click("#check-button")
                pages_page.wait_for(
                    "document.getElementById('check-panel').dataset.state === 'no-contact'"
                )
                browser.set_loopback_permission(setup_page.PAGES_ORIGIN, "granted")
                pages_page.click("#check-button")
                pages_page.wait_for(
                    "document.getElementById('check-panel').dataset.state === 'no-contact'"
                )
                self.assertIn(
                    "Får ikke kontakt med veiviseren",
                    pages_page.evaluate("document.getElementById('status-title').textContent"),
                )

                # Step 2: start the CLI WITHOUT --no-open (as install.sh / install.ps1 do).
                wizard = self._track(
                    harness.spawn_cli_wizard(
                        self.root,
                        self.env,
                        setup_port=local_port,
                        browser_log=browser_log,
                        opener_done_log=opener_done_log,
                    )
                )
                self.assertEqual(wizard.wait_for_port(), local_port)

                # The original tab automatically flips to green contact with "Neste".
                pages_page.wait_for(
                    "document.getElementById('connect-view').hidden === false"
                    " && document.getElementById('wizard-view').hidden === true"
                    " && document.getElementById('check-panel').dataset.state === 'contact'"
                    " && document.getElementById('check-button').textContent.trim() === 'Neste'",
                    timeout=10.0,
                )
                wizard.wait_for_stdout("Koblet til oppsettssiden i nettleseren.")

                # Synchronize deterministically with completion of the browser-open decision.
                harness.wait_for_opener_done(opener_done_log)
                opened_urls = (
                    [
                        line.strip()
                        for line in browser_log.read_text(encoding="utf-8").splitlines()
                        if line.strip()
                    ]
                    if browser_log.exists()
                    else []
                )
                self.assertEqual(
                    opened_urls,
                    [],
                    f"Must not open a new browser tab when an existing setup tab connected: {opened_urls}",
                )

                # Step 3: clicking "Neste" enters "Koble til tjenester" in the same tab.
                pages_page.click("#check-button")
                self._wait_for_remote_wizard_ready(pages_page)
                self.assertEqual(pages_page.target_id, pages_target_id)
                self.assertIn(
                    "Koble til tjenester",
                    pages_page.evaluate("document.getElementById('title-1').textContent"),
                )


@unittest.skipUnless(
    os.environ.get(REAL_PORT_ENV) == "1",
    f"Real fixed-port 28417 test runs only when {REAL_PORT_ENV}=1 (CI)",
)
class SetupPageRealPortBrowserTests(_BrowserAcceptanceBase):
    def test_real_setup_port_unmodified_pages_and_cli(self) -> None:
        """CI-only: unmodified pages/ and unmodified `python -I -m familiekilder` on port 28417."""

        local_port = setup_page.SETUP_PORT
        expected_footer = f"Datamappe: {_expected_display_root(self.root, self.home)}"

        wizard1 = self._track(
            harness.spawn_cli_wizard(
                self.root,
                self.env,
                cli_args=("--no-open",),
                unmodified_cli=True,
            )
        )
        self.assertEqual(wizard1.wait_for_port(), local_port)
        harness.wait_for_status(local_port)
        self.assertIn(f"Fast oppsettsside: {setup_page.PAGES_URL}", wizard1.stdout_text)

        with harness.LocalPagesServer(PAGES_DIR, local_port=local_port) as pages_server:
            with self._open_browser(pages_server) as browser:
                pages_page = browser.page
                pages_target_id = pages_page.target_id

                # Control: LNA blocks before grant.
                self._load_pages(pages_page)
                pages_page.click("#check-button")
                state = pages_page.wait_for(
                    "(() => {"
                    "  if (document.getElementById('wizard-view')?.hidden === false) return 'wizard';"
                    "  const s = document.getElementById('check-panel').dataset.state;"
                    "  return (s === 'no-contact' || s === 'connected') ? s : null;"
                    "})()"
                )
                if state != "no-contact":
                    self.fail(f"Local Network Access did not block on real port {local_port}")

                # Grant permission and connect directly into the remote wizard on Pages.
                browser.set_loopback_permission(setup_page.PAGES_ORIGIN, "granted")
                pages_page.click("#check-button")
                self._wait_for_remote_wizard_ready(pages_page)
                self.assertEqual(
                    pages_page.evaluate("document.getElementById('data-root').textContent.trim()"),
                    expected_footer,
                )

                # Hard-kill unmodified wizard -> same tab transitions seamlessly to no-contact.
                wizard1.kill()
                pages_page.wait_for(
                    "document.getElementById('wizard-view').hidden === true"
                    " && document.getElementById('connect-view').hidden === false"
                    " && document.getElementById('check-panel').dataset.state === 'no-contact'"
                )
                self.assertEqual(pages_page.target_id, pages_target_id)

                # Restart unmodified CLI on real port 28417 -> same tab detects contact and shows Neste.
                wizard2 = self._track(
                    harness.spawn_cli_wizard(
                        self.root,
                        self.env,
                        cli_args=("--no-open",),
                        unmodified_cli=True,
                    )
                )
                self.assertEqual(wizard2.wait_for_port(), local_port)
                harness.wait_for_status(local_port)
                pages_page.wait_for(
                    "document.getElementById('check-panel').dataset.state === 'contact'"
                    " && document.getElementById('check-button').textContent.trim() === 'Neste'",
                    timeout=10.0,
                )
                pages_page.click("#check-button")
                self._wait_for_remote_wizard_ready(pages_page)
                self.assertEqual(
                    pages_page.evaluate("document.getElementById('data-root').textContent.trim()"),
                    expected_footer,
                )


if __name__ == "__main__":
    unittest.main()
