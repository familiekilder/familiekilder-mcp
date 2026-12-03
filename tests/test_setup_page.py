from __future__ import annotations

from html.parser import HTMLParser
import os
from pathlib import Path
import re
import shutil
import subprocess
import unittest

from familiekilder import setup_page
from familiekilder.setup_page import (
    PAGES_URL,
    SESSION_PATH,
    SETUP_PORT,
    STATUS_APP,
    STATUS_PATH,
    STATUS_PROTOCOL,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
PAGES_DIR = PROJECT_ROOT / "pages"
ROOT_INDEX = PAGES_DIR / "index.html"
SETUP_DIR = PAGES_DIR / "oppsett"
SETUP_HTML = SETUP_DIR / "index.html"
SETUP_CSS = SETUP_DIR / "oppsett.css"
SETUP_JS = SETUP_DIR / "oppsett.js"
SHARED_WIZARD_CSS = SETUP_DIR / "setup.css"
SHARED_WIZARD_JS = SETUP_DIR / "setup.js"
PACKAGE_SETUP_DIR = Path(setup_page.__file__).parent / "data/setup"

LOCAL_ORIGIN = f"http://127.0.0.1:{SETUP_PORT}"
LOCAL_URL = f"{LOCAL_ORIGIN}/"
ALLOWED_TEXT_EXTENSIONS = {".html", ".css", ".js", ".sh", ".ps1"}
ALLOWED_EXTERNAL_LINKS = {
    LOCAL_URL,
    "https://brave.com/download/",
    "https://www.google.com/chrome/",
    "https://www.microsoft.com/edge",
    "https://id.hoopit.io/security/access-tokens/",
    "https://github.com/familiekilder/familiekilder-mcp/blob/main/docs/kom-i-gang.md",
}


class _HtmlInspector(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.elements: list[tuple[str, dict[str, str | None]]] = []
        self.inline_styles: list[str] = []
        self.inline_scripts: list[str] = []
        self.event_handlers: list[tuple[str, str]] = []
        self.links_by_id: dict[str, dict[str, str | None]] = {}
        self.text_by_id: dict[str, str] = {}
        self.noscript_chunks: list[str] = []
        self._stack: list[tuple[str, str | None]] = []
        self._in_script = False
        self._script_has_src = False
        self._in_noscript = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attr_map = dict(attrs)
        self.elements.append((tag, attr_map))
        element_id = attr_map.get("id")
        self._stack.append((tag, element_id))

        if tag == "style":
            self.inline_styles.append("<style>")
        if "style" in attr_map:
            self.inline_styles.append(f"<{tag} style=...>")
        for name in attr_map:
            if name.lower().startswith("on"):
                self.event_handlers.append((tag, name))

        if tag == "script":
            self._in_script = True
            self._script_has_src = bool(attr_map.get("src"))
            if not self._script_has_src:
                self.inline_scripts.append("<script> without src")
        if tag == "noscript":
            self._in_noscript = True
        if tag == "a" and element_id:
            self.links_by_id[element_id] = attr_map

    def handle_endtag(self, tag: str) -> None:
        if tag == "script":
            self._in_script = False
            self._script_has_src = False
        if tag == "noscript":
            self._in_noscript = False
        for index in range(len(self._stack) - 1, -1, -1):
            if self._stack[index][0] == tag:
                del self._stack[index:]
                break

    def handle_data(self, data: str) -> None:
        if self._in_script and data.strip():
            self.inline_scripts.append(data.strip())
        if self._in_noscript:
            self.noscript_chunks.append(data)
        for _, element_id in self._stack:
            if element_id:
                self.text_by_id[element_id] = self.text_by_id.get(element_id, "") + data


def _parse_html(path: Path) -> _HtmlInspector:
    parser = _HtmlInspector()
    parser.feed(path.read_text(encoding="utf-8"))
    parser.close()
    return parser


def _extract_csp(inspector: _HtmlInspector) -> dict[str, str]:
    csp_values = [
        attrs.get("content") or ""
        for tag, attrs in inspector.elements
        if tag == "meta" and (attrs.get("http-equiv") or "").lower() == "content-security-policy"
    ]
    if len(csp_values) != 1:
        raise AssertionError(f"Expected one CSP meta tag, found {len(csp_values)}")
    directives: dict[str, str] = {}
    for raw_part in csp_values[0].split(";"):
        part = raw_part.strip()
        if not part:
            continue
        name, _, value = part.partition(" ")
        directives[name] = value.strip()
    return directives


class SetupPageStaticTests(unittest.TestCase):
    def test_pages_contains_only_utf8_text_files(self) -> None:
        files = sorted(path for path in PAGES_DIR.rglob("*") if path.is_file())
        self.assertEqual(
            [path.relative_to(PAGES_DIR).as_posix() for path in files],
            [
                "index.html",
                "install.ps1",
                "install.sh",
                "oppsett/index.html",
                "oppsett/oppsett.css",
                "oppsett/oppsett.js",
                "oppsett/setup.css",
                "oppsett/setup.js",
            ],
        )
        for path in files:
            self.assertIn(path.suffix, ALLOWED_TEXT_EXTENSIONS, path)
            raw = path.read_bytes()
            self.assertNotIn(b"\x00", raw, path)
            raw.decode("utf-8")

    def test_shared_setup_assets_match_package_data(self) -> None:
        self.assertEqual(
            SHARED_WIZARD_JS.read_bytes(),
            (PACKAGE_SETUP_DIR / "setup.js").read_bytes(),
            "pages/oppsett/setup.js must stay identical to src/familiekilder/data/setup/setup.js",
        )
        self.assertEqual(
            SHARED_WIZARD_CSS.read_bytes(),
            (PACKAGE_SETUP_DIR / "setup.css").read_bytes(),
            "pages/oppsett/setup.css must stay identical to src/familiekilder/data/setup/setup.css",
        )
        local_html = _parse_html(PACKAGE_SETUP_DIR / "index.html")
        remote_html = _parse_html(SETUP_HTML)
        local_ids = [attrs["id"] for _, attrs in local_html.elements if attrs.get("id")]
        remote_ids = [attrs["id"] for _, attrs in remote_html.elements if attrs.get("id")]
        self.assertEqual(len(remote_ids), len(set(remote_ids)), "Duplicate id in pages/oppsett/index.html")
        self.assertEqual(set(local_ids) - set(remote_ids), set())

    def test_root_index_redirects_and_links_to_oppsett(self) -> None:
        inspector = _parse_html(ROOT_INDEX)
        refreshes = [
            attrs.get("content") or ""
            for tag, attrs in inspector.elements
            if tag == "meta" and (attrs.get("http-equiv") or "").lower() == "refresh"
        ]
        self.assertEqual(len(refreshes), 1)
        self.assertIn("url=oppsett/", refreshes[0].lower())
        hrefs = [attrs.get("href") for tag, attrs in inspector.elements if tag == "a"]
        self.assertIn("oppsett/", hrefs)

    def test_constants_match_across_python_html_js_and_csp(self) -> None:
        inspector = _parse_html(SETUP_HTML)
        csp = _extract_csp(inspector)
        self.assertEqual(csp.get("default-src"), "'none'")
        self.assertEqual(csp.get("script-src"), "'self'")
        self.assertEqual(csp.get("style-src"), "'self'")
        self.assertEqual(csp.get("base-uri"), "'none'")
        self.assertEqual(csp.get("form-action"), "'none'")
        self.assertEqual(csp.get("connect-src"), LOCAL_ORIGIN)

        for link_id, label in (
            ("continue-link", "Åpne lokal veiviser"),
            ("direct-link", "Åpne veiviseren direkte"),
        ):
            self.assertIn(link_id, inspector.links_by_id)
            attrs = inspector.links_by_id[link_id]
            self.assertEqual(attrs.get("href"), LOCAL_URL)
            self.assertEqual(attrs.get("target"), "_blank")
            self.assertEqual(attrs.get("rel"), "noopener noreferrer")
            self.assertEqual(inspector.text_by_id[link_id].strip(), label)

        js_text = SETUP_JS.read_text(encoding="utf-8")
        self.assertRegex(js_text, rf"\bconst SETUP_PORT = {SETUP_PORT};")
        self.assertEqual(len(re.findall(rf"\b{SETUP_PORT}\b", js_text)), 1)
        self.assertIn(f"const STATUS_PATH = '{STATUS_PATH}';", js_text)
        self.assertIn(f"const SESSION_PATH = '{SESSION_PATH}';", js_text)
        self.assertIn(f"const STATUS_APP = '{STATUS_APP}';", js_text)
        protocol_match = re.search(r"const SUPPORTED_PROTOCOLS = \[([^\]]+)\];", js_text)
        self.assertIsNotNone(protocol_match)
        protocols = [
            int(item.strip()) for item in protocol_match.group(1).split(",") if item.strip()
        ]
        self.assertIn(STATUS_PROTOCOL, protocols)

        wizard_js = (PACKAGE_SETUP_DIR / "setup.js").read_text(encoding="utf-8")
        self.assertRegex(wizard_js, rf"(?m)^const SETUP_PORT = {SETUP_PORT};$")
        self.assertIn(f"const PAGES_URL = '{PAGES_URL}';", wizard_js)

    def test_no_external_resources_and_no_inline_script_or_style(self) -> None:
        for html_path in (ROOT_INDEX, SETUP_HTML):
            inspector = _parse_html(html_path)
            self.assertEqual(inspector.inline_styles, [], html_path)
            self.assertEqual(inspector.inline_scripts, [], html_path)
            self.assertEqual(inspector.event_handlers, [], html_path)
            for tag, attrs in inspector.elements:
                for attr_name in ("src", "href", "action", "poster", "data"):
                    value = attrs.get(attr_name)
                    if not value:
                        continue
                    lowered = value.strip().lower()
                    if tag == "a" and attr_name == "href" and lowered in ALLOWED_EXTERNAL_LINKS:
                        continue
                    self.assertFalse(
                        lowered.startswith(("http://", "https://", "//", "data:", "javascript:")),
                        f"{html_path} has external or disallowed {tag}[{attr_name}]={value!r}",
                    )

        for css_path in (SETUP_CSS, SHARED_WIZARD_CSS):
            css_text = css_path.read_text(encoding="utf-8")
            self.assertNotIn("url(", css_text.lower(), css_path)
            self.assertNotIn("@import", css_text.lower(), css_path)

        js_text = SETUP_JS.read_text(encoding="utf-8")
        for forbidden in (
            "innerHTML",
            "outerHTML",
            "insertAdjacentHTML",
            "document.write",
            "localStorage",
            "sessionStorage",
            "document.cookie",
            "indexedDB",
            "window.open",
            "https://",
        ):
            self.assertNotIn(forbidden, js_text)

    def test_noscript_agent_message_and_safari_note_exist_in_static_html(self) -> None:
        inspector = _parse_html(SETUP_HTML)
        noscript_text = " ".join("".join(inspector.noscript_chunks).split())
        self.assertIn("JavaScript", noscript_text)
        self.assertIn("direkte", noscript_text)

        self.assertEqual(
            inspector.text_by_id["install-command-unix"].strip(),
            's=$(curl -fsSL https://familiekilder.github.io/familiekilder-mcp/install.sh) && sh -c "$s"',
        )
        self.assertEqual(
            inspector.text_by_id["install-command-windows"].strip(),
            "irm https://familiekilder.github.io/familiekilder-mcp/install.ps1 | iex",
        )
        self.assertEqual(inspector.links_by_id["install-sh-link"].get("href"), "../install.sh")
        self.assertEqual(inspector.links_by_id["install-ps1-link"].get("href"), "../install.ps1")
        self.assertEqual(
            inspector.links_by_id["manual-install-link"].get("href"),
            "https://github.com/familiekilder/familiekilder-mcp/blob/main/docs/kom-i-gang.md",
        )

        message = inspector.text_by_id["agent-message"]
        self.assertNotIn("`", message)
        lines = message.splitlines()
        self.assertEqual(len(lines), 4)
        self.assertIn(
            "Åpne det eksisterende Familiekilder-oppsettet på denne maskinen igjen.",
            lines[0],
        )
        self.assertEqual(
            lines[1],
            "macOS/Linux: ~/familiekilder-mcp/.private/venv/bin/python -I -m familiekilder setup --no-open",
        )
        self.assertEqual(
            lines[2],
            'Windows (PowerShell): & "$HOME\\familiekilder-mcp\\.private\\venv\\Scripts\\python.exe" -I -m familiekilder setup --no-open',
        )
        self.assertIn(LOCAL_ORIGIN, lines[3])
        self.assertIn("--root", lines[3])
        self.assertIn("--profile", lines[3])

        direct_section_text = inspector.text_by_id["direct-section"]
        self.assertIn("Safari", direct_section_text)
        self.assertIn("Åpne veiviseren direkte", direct_section_text)

        roles = [attrs.get("role") for _, attrs in inspector.elements if attrs.get("role")]
        self.assertIn("status", roles)


NODE_HARNESS = r"""
'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const htmlPath = process.argv[2];
const jsPath = process.argv[3];
const htmlSource = fs.readFileSync(htmlPath, 'utf8');
const jsSource = fs.readFileSync(jsPath, 'utf8');

function extractPreText(html, id) {
  const match = html.match(new RegExp(`<pre id="${id}"[^>]*>([\\s\\S]*?)<\\/pre>`));
  assert.ok(match, `${id} pre block not found in HTML`);
  return match[1].replace(/&amp;/g, '&').replace(/&lt;/g, '<').replace(/&gt;/g, '>');
}

const AGENT_MESSAGE = extractPreText(htmlSource, 'agent-message');
const INSTALL_COMMAND_UNIX = extractPreText(htmlSource, 'install-command-unix');
const INSTALL_COMMAND_WINDOWS = extractPreText(htmlSource, 'install-command-windows');

function createFakeElement(id, initial = {}) {
  const listeners = new Map();
  const attributes = new Map();
  return {
    id,
    hidden: Boolean(initial.hidden),
    textContent: initial.textContent || '',
    className: initial.className || '',
    dataset: Object.assign({}, initial.dataset || {}),
    href: initial.href || '',
    target: initial.target || '',
    rel: initial.rel || '',
    addEventListener(type, fn) {
      if (!listeners.has(type)) listeners.set(type, new Set());
      listeners.get(type).add(fn);
    },
    removeEventListener(type, fn) {
      if (listeners.has(type)) listeners.get(type).delete(fn);
    },
    click() {
      const set = listeners.get('click');
      if (set) {
        for (const fn of Array.from(set)) fn({ target: this });
      }
    },
    dispatchKeydown(key) {
      let prevented = false;
      const set = listeners.get('keydown');
      if (set) {
        const event = {
          key,
          target: this,
          preventDefault() {
            prevented = true;
          },
        };
        for (const fn of Array.from(set)) fn(event);
      }
      return prevented;
    },
    setAttribute(name, value) {
      attributes.set(name, String(value));
    },
    removeAttribute(name) {
      attributes.delete(name);
    },
    getAttribute(name) {
      return attributes.has(name) ? attributes.get(name) : null;
    },
  };
}

function createFakePermissionStatus(initialState) {
  const listeners = new Set();
  const status = {
    state: initialState,
    onchange: null,
    addEventListener(type, fn) {
      if (type === 'change') listeners.add(fn);
    },
    removeEventListener(type, fn) {
      if (type === 'change') listeners.delete(fn);
    },
    listenerCount() {
      return listeners.size + (this.onchange ? 1 : 0);
    },
    setState(nextState) {
      this.state = nextState;
      for (const fn of Array.from(listeners)) fn({ target: this });
      if (typeof this.onchange === 'function') this.onchange({ target: this });
    },
  };
  return status;
}

function createDeferred() {
  let resolve;
  let reject;
  const promise = new Promise((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

function createFakeAbortControllerClass() {
  return class FakeAbortController {
    constructor() {
      this._listeners = new Set();
      this.signal = {
        aborted: false,
        addEventListener: (type, fn) => {
          if (type === 'abort') this._listeners.add(fn);
        },
        removeEventListener: (type, fn) => {
          if (type === 'abort') this._listeners.delete(fn);
        },
      };
    }
    abort() {
      if (this.signal.aborted) return;
      this.signal.aborted = true;
      for (const fn of Array.from(this._listeners)) fn();
    }
  };
}

async function flushMicrotasks(rounds = 24) {
  for (let i = 0; i < rounds; i += 1) {
    await Promise.resolve();
  }
}

function createHarness(options = {}) {
  let now = 0;
  let nextTimerId = 1;
  const timers = new Map();
  const events = [];
  const fetchCalls = [];
  const permissionQueries = [];
  const selectionLog = [];
  const clipboardWrites = [];

  const elements = {
    'connect-view': createFakeElement('connect-view', { hidden: false }),
    'wizard-view': createFakeElement('wizard-view', { hidden: true }),
    'closed-view': createFakeElement('closed-view', { hidden: true }),
    'local-label': createFakeElement('local-label', { hidden: true }),
    'version': createFakeElement('version', { textContent: 'familiekilder-mcp' }),
    'data-root': createFakeElement('data-root', { textContent: '' }),
    'closed-title': createFakeElement('closed-title'),
    'reopen-button': createFakeElement('reopen-button'),
    'check-panel': createFakeElement('check-panel', { hidden: true, dataset: { state: 'idle' } }),
    'status-region': createFakeElement('status-region'),
    'status-title': createFakeElement('status-title'),
    'status-detail': createFakeElement('status-detail'),
    'status-prompt-help': createFakeElement('status-prompt-help', { hidden: true }),
    'status-denied': createFakeElement('status-denied', { hidden: true }),
    'continue-link': createFakeElement('continue-link', {
      hidden: true,
      href: 'http://127.0.0.1:28417/',
      target: '_blank',
      rel: 'noopener noreferrer',
      textContent: 'Åpne lokal veiviser',
    }),
    'check-button': createFakeElement('check-button', { textContent: 'Koble til' }),
    'other-address-note': createFakeElement('other-address-note', { hidden: true }),
    'install-section': createFakeElement('install-section'),
    'platform-tabs': createFakeElement('platform-tabs', { hidden: true }),
    'platform-unix': createFakeElement('platform-unix', { className: 'platform-tab active' }),
    'platform-windows': createFakeElement('platform-windows', { className: 'platform-tab' }),
    'install-panel-unix': createFakeElement('install-panel-unix', { hidden: false }),
    'install-panel-windows': createFakeElement('install-panel-windows', { hidden: false }),
    'install-command-unix': createFakeElement('install-command-unix', { textContent: INSTALL_COMMAND_UNIX }),
    'install-command-windows': createFakeElement('install-command-windows', { textContent: INSTALL_COMMAND_WINDOWS }),
    'copy-install': createFakeElement('copy-install', { hidden: true }),
    'copy-install-feedback': createFakeElement('copy-install-feedback', { hidden: true }),
    'agent-message': createFakeElement('agent-message', { textContent: AGENT_MESSAGE }),
    'copy-message': createFakeElement('copy-message', { hidden: true }),
    'copy-feedback': createFakeElement('copy-feedback', { hidden: true }),
  };

  const wizardLog = [];
  let wizardCallbacks = null;
  const wizardController = options.missingWizardController
    ? undefined
    : {
        async connect(opts) {
          wizardLog.push({ op: 'connect', origin: opts.origin, token: opts.token, notice: opts.notice });
          wizardCallbacks = opts;
          if (options.wizardConnect) {
            return options.wizardConnect(opts);
          }
          return true;
        },
        focusCurrentStep() {
          wizardLog.push({ op: 'focusCurrentStep' });
        },
        disconnect() {
          wizardLog.push({ op: 'disconnect' });
        },
      };

  const focusedIds = [];
  for (const el of Object.values(elements)) {
    el.focus = () => {
      focusedIds.push(el.id);
      document.activeElement = el;
    };
    el.contains = (target) => target === el || (el.id === 'wizard-view' && target && target._inWizard);
  }

  const selection = {
    ranges: [],
    removeAllRanges() {
      this.ranges = [];
      selectionLog.push('removeAllRanges');
    },
    addRange(range) {
      this.ranges.push(range);
      selectionLog.push({ added: range.node.id });
    },
  };

  const documentListeners = new Map();
  const windowListeners = new Map();

  const document = {
    readyState: 'complete',
    visibilityState: 'visible',
    activeElement: null,
    getElementById(id) {
      assert.ok(Object.prototype.hasOwnProperty.call(elements, id), `Unknown element id: ${id}`);
      return elements[id];
    },
    createRange() {
      return {
        node: null,
        selectNodeContents(node) {
          this.node = node;
          selectionLog.push({ selected: node.id });
        },
      };
    },
    addEventListener(type, fn) {
      if (!documentListeners.has(type)) documentListeners.set(type, new Set());
      documentListeners.get(type).add(fn);
    },
    dispatchEvent(type) {
      for (const fn of [...(documentListeners.get(type) || [])]) {
        fn();
      }
    },
  };

  const fakeSetTimeout = (fn, delay) => {
    const id = nextTimerId++;
    timers.set(id, { id, fn, runAt: now + Number(delay || 0) });
    return id;
  };
  const fakeClearTimeout = (id) => {
    timers.delete(id);
  };

  async function advance(ms) {
    const target = now + ms;
    while (true) {
      let next = null;
      for (const entry of timers.values()) {
        if (entry.runAt <= target && (!next || entry.runAt < next.runAt || (entry.runAt === next.runAt && entry.id < next.id))) {
          next = entry;
        }
      }
      if (!next) break;
      timers.delete(next.id);
      now = next.runAt;
      next.fn();
      await flushMicrotasks();
    }
    now = target;
    await flushMicrotasks();
  }

  const fetchImpl = options.fetch || ((url, opts) => {
    const deferred = createDeferred();
    if (opts && opts.signal) {
      opts.signal.addEventListener('abort', () => {
        const err = new Error('Aborted');
        err.name = 'AbortError';
        deferred.reject(err);
      });
    }
    return deferred.promise;
  });

  const wrappedFetch = (url, opts) => {
    events.push('fetch');
    const record = { url, opts };
    fetchCalls.push(record);
    return fetchImpl(url, opts, record);
  };

  let permissionsObj;
  if (options.permissions === null) {
    permissionsObj = undefined;
  } else if (typeof options.permissions === 'function') {
    permissionsObj = {
      query(descriptor) {
        events.push(`permissions:${descriptor.name}`);
        permissionQueries.push(descriptor.name);
        return options.permissions(descriptor);
      },
    };
  } else {
    permissionsObj = {
      query(descriptor) {
        events.push(`permissions:${descriptor.name}`);
        permissionQueries.push(descriptor.name);
        return Promise.resolve(createFakePermissionStatus('granted'));
      },
    };
  }

  let clipboardObj;
  if (options.clipboard === null) {
    clipboardObj = undefined;
  } else if (typeof options.clipboard === 'function') {
    clipboardObj = {
      writeText(text) {
        clipboardWrites.push(text);
        return options.clipboard(text);
      },
    };
  } else {
    clipboardObj = {
      writeText(text) {
        clipboardWrites.push(text);
        return Promise.resolve();
      },
    };
  }

  const navigator = {};
  if (options.platform !== undefined) navigator.platform = options.platform;
  if (permissionsObj !== undefined) navigator.permissions = permissionsObj;
  if (clipboardObj !== undefined) navigator.clipboard = clipboardObj;

  const sandbox = {
    document,
    navigator,
    fetch: wrappedFetch,
    setTimeout: fakeSetTimeout,
    clearTimeout: fakeClearTimeout,
    Date: { now: () => now },
    AbortController: createFakeAbortControllerClass(),
    getSelection: () => selection,
    FamiliekilderSetup: wizardController,
    addEventListener(type, fn) {
      if (!windowListeners.has(type)) windowListeners.set(type, new Set());
      windowListeners.get(type).add(fn);
    },
    Promise,
    Error,
    TypeError,
    Object,
    Array,
    Boolean,
    Number,
  };
  sandbox.window = sandbox;
  sandbox.self = sandbox;
  sandbox.top = options.embedded ? {} : sandbox;
  sandbox.globalThis = sandbox;

  vm.runInNewContext(jsSource, sandbox, { filename: 'oppsett.js' });

  return {
    document,
    elements,
    events,
    fetchCalls,
    permissionQueries,
    selection,
    selectionLog,
    clipboardWrites,
    focusedIds,
    timers,
    wizardLog,
    getWizardCallbacks: () => wizardCallbacks,
    dispatchWindowEvent(type) {
      for (const fn of [...(windowListeners.get(type) || [])]) {
        fn();
      }
    },
    advance,
    flushMicrotasks,
  };
}

function okJsonResponse(payload) {
  return {
    ok: true,
    status: 200,
    json: () => Promise.resolve(payload),
  };
}

function defaultRemoteFetch(token = 'fictional-token') {
  return (url) => {
    if (url === 'http://127.0.0.1:28417/status') {
      return Promise.resolve(okJsonResponse({ app: 'familiekilder-mcp', protocol: 2 }));
    }
    if (url === 'http://127.0.0.1:28417/api/session') {
      return Promise.resolve(okJsonResponse({ token, protocol: 2 }));
    }
    return Promise.reject(new Error(`Unexpected URL: ${url}`));
  };
}

async function testIdleClickAndFullHandshake() {
  const pendingStatus = createDeferred();
  const pendingSession = createDeferred();
  const pendingPerm = createDeferred();
  const h = createHarness({
    fetch: (url) => {
      if (url === 'http://127.0.0.1:28417/status') return pendingStatus.promise;
      if (url === 'http://127.0.0.1:28417/api/session') return pendingSession.promise;
      throw new Error(`Unexpected URL: ${url}`);
    },
    permissions: () => pendingPerm.promise,
  });

  // Initial idle state after load; init queried permission once, made zero fetches.
  assert.equal(h.elements['check-panel'].hidden, false);
  assert.equal(h.elements['connect-view'].hidden, false);
  assert.equal(h.elements['wizard-view'].hidden, true);
  assert.equal(h.elements['check-panel'].dataset.state, 'idle');
  assert.equal(h.elements['check-button'].textContent, 'Koble til');
  assert.equal(h.elements['continue-link'].hidden, true);
  assert.equal(h.elements['other-address-note'].hidden, true);
  assert.equal(h.elements['copy-message'].hidden, false);
  assert.equal(h.fetchCalls.length, 0);

  h.elements['check-button'].click();

  // Fetch starts synchronously inside click handler before the click's permissions.query resolves.
  assert.equal(h.fetchCalls.length, 1);
  assert.equal(h.events[1], 'fetch');
  assert.equal(h.events[2], 'permissions:loopback-network');
  assert.equal(h.fetchCalls[0].url, 'http://127.0.0.1:28417/status');
  assert.equal(h.fetchCalls[0].opts.cache, 'no-store');
  assert.equal(h.fetchCalls[0].opts.credentials, 'omit');
  assert.equal(h.fetchCalls[0].opts.redirect, 'error');
  assert.equal(h.fetchCalls[0].opts.headers, undefined);
  assert.equal(h.elements['check-panel'].dataset.state, 'checking');
  assert.equal(h.elements['check-panel'].getAttribute('aria-busy'), 'true');
  assert.equal(h.elements['check-button'].textContent, 'Prøv igjen');

  pendingPerm.resolve(createFakePermissionStatus('prompt'));
  await flushMicrotasks();

  pendingStatus.resolve(okJsonResponse({ app: 'familiekilder-mcp', protocol: 2 }));
  await flushMicrotasks();

  // Handshake proceeds to POST /api/session with JSON body.
  assert.equal(h.fetchCalls.length, 2);
  assert.equal(h.fetchCalls[1].url, 'http://127.0.0.1:28417/api/session');
  assert.equal(h.fetchCalls[1].opts.method, 'POST');
  assert.equal(h.fetchCalls[1].opts.credentials, 'omit');
  assert.equal(h.fetchCalls[1].opts.redirect, 'error');
  assert.equal(h.fetchCalls[1].opts.headers['Content-Type'], 'application/json');
  assert.equal(h.fetchCalls[1].opts.body, '{}');

  pendingSession.resolve(okJsonResponse({ token: 'tok-1', protocol: 2 }));
  await flushMicrotasks();

  assert.equal(h.elements['connect-view'].hidden, true);
  assert.equal(h.elements['wizard-view'].hidden, false);
  assert.equal(h.elements['local-label'].hidden, false);
  assert.equal(h.elements['check-panel'].dataset.state, 'connected');
  assert.equal(h.elements['check-panel'].getAttribute('aria-busy'), null);
  assert.equal(h.timers.size, 0);
  const connects = h.wizardLog.filter((entry) => entry.op === 'connect');
  assert.equal(connects.length, 1);
  assert.equal(connects[0].origin, 'http://127.0.0.1:28417');
  assert.equal(connects[0].token, 'tok-1');
}

async function testAutoConnectWhenAlreadyGranted() {
  const h = createHarness({
    fetch: defaultRemoteFetch('auto-tok'),
    permissions: () => Promise.resolve(createFakePermissionStatus('granted')),
  });
  await flushMicrotasks();

  assert.equal(h.fetchCalls.length, 2);
  assert.equal(h.elements['connect-view'].hidden, true);
  assert.equal(h.elements['wizard-view'].hidden, false);
  const connects = h.wizardLog.filter((entry) => entry.op === 'connect');
  assert.equal(connects.length, 1);
  assert.equal(connects[0].token, 'auto-tok');
}

async function testDeniedPermission() {
  const permStatus = createFakePermissionStatus('denied');
  const h = createHarness({
    fetch: () => Promise.reject(new TypeError('Failed to fetch')),
    permissions: () => Promise.resolve(permStatus),
  });
  await flushMicrotasks();
  assert.equal(h.fetchCalls.length, 0);
  assert.equal(h.elements['check-panel'].dataset.state, 'idle');

  h.elements['check-button'].click();
  await flushMicrotasks();

  assert.equal(h.elements['check-panel'].dataset.state, 'no-contact');
  assert.equal(
    h.elements['status-title'].textContent,
    'Kan ikke koble til fra denne siden',
  );
  assert.equal(h.elements['status-denied'].hidden, false);
  // Blocked local access: the direct link leads on, not the install command.
  assert.equal(h.elements['continue-link'].hidden, false);
  assert.equal(h.elements['other-address-note'].hidden, false);
  assert.equal(h.elements['status-detail'].hidden, true);
  assert.equal(h.elements['check-button'].className, 'secondary');
  assert.ok(h.permissionQueries.length >= 2, 'Permission should be re-read after failure');
}

async function testPromptToGrantedToHang() {
  const permStatus = createFakePermissionStatus('prompt');
  const h = createHarness({
    fetch: (_url, opts) =>
      new Promise((_res, rej) => {
        opts.signal.addEventListener('abort', () => rej(new Error('Aborted')));
      }),
    permissions: () => Promise.resolve(permStatus),
  });
  await flushMicrotasks();

  h.elements['check-button'].click();
  await flushMicrotasks();

  // After 30 s in prompt: still checking, not aborted, prompt help still hidden.
  await h.advance(30000);
  assert.equal(h.elements['check-panel'].dataset.state, 'checking');
  assert.equal(h.fetchCalls[0].opts.signal.aborted, false);
  assert.equal(h.elements['status-prompt-help'].hidden, true);

  // After 60 s total in prompt: neutral help appears WITHOUT aborting.
  await h.advance(30000);
  assert.equal(h.elements['check-panel'].dataset.state, 'checking');
  assert.equal(h.fetchCalls[0].opts.signal.aborted, false);
  assert.equal(h.elements['status-prompt-help'].hidden, false);

  // Even at 90 s still in prompt, do not abort.
  await h.advance(30000);
  assert.equal(h.fetchCalls[0].opts.signal.aborted, false);

  // Permission changes to granted: prompt help clears and 5 s timer starts now.
  permStatus.setState('granted');
  await flushMicrotasks();
  assert.equal(h.elements['status-prompt-help'].hidden, true);
  assert.equal(permStatus.listenerCount(), 0);

  await h.advance(4999);
  assert.equal(h.elements['check-panel'].dataset.state, 'checking');
  assert.equal(h.fetchCalls[0].opts.signal.aborted, false);

  await h.advance(1);
  assert.equal(h.fetchCalls[0].opts.signal.aborted, true);
  assert.equal(h.elements['check-panel'].dataset.state, 'no-contact');
  assert.equal(h.elements['status-denied'].hidden, true);
}

async function testPromptToDenied() {
  const permStatus = createFakePermissionStatus('prompt');
  const pendingFetch = createDeferred();
  const h = createHarness({
    fetch: () => pendingFetch.promise,
    permissions: () => Promise.resolve(permStatus),
  });
  await flushMicrotasks();

  h.elements['check-button'].click();
  await flushMicrotasks();
  assert.equal(h.elements['check-panel'].dataset.state, 'checking');

  permStatus.setState('denied');
  pendingFetch.reject(new TypeError('Failed to fetch'));
  await flushMicrotasks();

  assert.equal(h.elements['check-panel'].dataset.state, 'no-contact');
  assert.equal(h.elements['status-denied'].hidden, false);
  assert.equal(permStatus.listenerCount(), 0);
  assert.equal(h.timers.size, 0);
}

async function testUnsupportedPermissionsAndFallback() {
  // Fallback from loopback-network to local-network-access uses 5 s timeout when granted.
  const hFallback = createHarness({
    fetch: (_url, opts) =>
      new Promise((_res, rej) => {
        opts.signal.addEventListener('abort', () => rej(new Error('Aborted')));
      }),
    permissions: (descriptor) => {
      if (descriptor.name === 'loopback-network') {
        return Promise.reject(new TypeError('Unsupported permission'));
      }
      return Promise.resolve(createFakePermissionStatus('granted'));
    },
  });
  await flushMicrotasks();
  assert.deepEqual(hFallback.permissionQueries.slice(0, 2), [
    'loopback-network',
    'local-network-access',
  ]);
  await hFallback.advance(4999);
  assert.equal(hFallback.elements['check-panel'].dataset.state, 'checking');
  await hFallback.advance(1);
  assert.equal(hFallback.elements['check-panel'].dataset.state, 'no-contact');
  assert.equal(hFallback.elements['status-denied'].hidden, true);

  // Neither permission name supported: 60 s timeout.
  const hUnknown = createHarness({
    fetch: (_url, opts) =>
      new Promise((_res, rej) => {
        opts.signal.addEventListener('abort', () => rej(new Error('Aborted')));
      }),
    permissions: () => {
      throw new TypeError('Unsupported permission');
    },
  });
  hUnknown.elements['check-button'].click();
  await flushMicrotasks();
  await hUnknown.advance(59999);
  assert.equal(hUnknown.elements['check-panel'].dataset.state, 'checking');
  assert.equal(hUnknown.fetchCalls[0].opts.signal.aborted, false);
  await hUnknown.advance(1);
  assert.equal(hUnknown.fetchCalls[0].opts.signal.aborted, true);
  assert.equal(hUnknown.elements['check-panel'].dataset.state, 'no-contact');
  assert.equal(hUnknown.elements['status-denied'].hidden, true);

  // Missing navigator.permissions still works for both click-connect and timeout.
  const hMissing = createHarness({
    fetch: defaultRemoteFetch('tok-missing-perm'),
    permissions: null,
  });
  assert.equal(hMissing.fetchCalls.length, 0);
  hMissing.elements['check-button'].click();
  await flushMicrotasks();
  assert.equal(hMissing.elements['wizard-view'].hidden, false);
}

async function testTimeoutWhenGranted() {
  const h = createHarness({
    fetch: (_url, opts) =>
      new Promise((_res, rej) => {
        opts.signal.addEventListener('abort', () => rej(new Error('Aborted')));
      }),
    permissions: () => Promise.resolve(createFakePermissionStatus('granted')),
  });
  await flushMicrotasks();
  await h.advance(4999);
  assert.equal(h.elements['check-panel'].dataset.state, 'checking');
  await h.advance(1);
  assert.equal(h.fetchCalls[0].opts.signal.aborted, true);
  assert.equal(h.elements['check-panel'].dataset.state, 'no-contact');
  assert.equal(h.elements['status-denied'].hidden, true);
}

async function testForeignInvalidAndIncompatibleResponses() {
  const invalidResponses = [
    // Foreign HTML / non-JSON body.
    { ok: true, status: 200, json: () => Promise.reject(new SyntaxError('Unexpected token <')) },
    // Non-OK status even with valid payload.
    {
      ok: false,
      status: 503,
      json: () => Promise.resolve({ app: 'familiekilder-mcp', protocol: 2 }),
    },
    // Foreign JSON shape.
    okJsonResponse({ status: 'ok' }),
    // Wrong app.
    okJsonResponse({ app: 'other-app', protocol: 2 }),
    // Wrong protocol type.
    okJsonResponse({ app: 'familiekilder-mcp', protocol: '2' }),
    // Null payload.
    okJsonResponse(null),
  ];

  for (const response of invalidResponses) {
    const h = createHarness({
      fetch: () => Promise.resolve(response),
      permissions: () => Promise.resolve(createFakePermissionStatus('prompt')),
    });
    h.elements['check-button'].click();
    await flushMicrotasks();
    assert.equal(h.elements['check-panel'].dataset.state, 'no-contact');
    assert.equal(h.elements['continue-link'].hidden, true);
    assert.equal(h.elements['status-denied'].hidden, true);
  }

  // Legacy protocol 1 and unknown newer protocol 99 show local fallback link instead of no-contact.
  for (const protocol of [1, 99]) {
    const h = createHarness({
      fetch: () => Promise.resolve(okJsonResponse({ app: 'familiekilder-mcp', protocol })),
      permissions: () => Promise.resolve(createFakePermissionStatus('prompt')),
    });
    h.elements['check-button'].click();
    await flushMicrotasks();
    assert.equal(h.elements['check-panel'].dataset.state, 'incompatible');
    assert.equal(h.elements['continue-link'].hidden, false);
    assert.equal(h.elements['other-address-note'].hidden, false);
    assert.equal(h.elements['wizard-view'].hidden, true);
  }

  // Valid /status (protocol 2) followed by incompatible /api/session (protocol 3) shows local fallback.
  const hSessionMismatch = createHarness({
    fetch: (url) => {
      if (url === 'http://127.0.0.1:28417/status') {
        return Promise.resolve(okJsonResponse({ app: 'familiekilder-mcp', protocol: 2 }));
      }
      return Promise.resolve(okJsonResponse({ token: 'tok-v3', protocol: 3 }));
    },
    permissions: () => Promise.resolve(createFakePermissionStatus('prompt')),
  });
  hSessionMismatch.elements['check-button'].click();
  await flushMicrotasks();
  assert.equal(hSessionMismatch.elements['check-panel'].dataset.state, 'incompatible');
  assert.equal(hSessionMismatch.elements['continue-link'].hidden, false);
  assert.equal(hSessionMismatch.elements['wizard-view'].hidden, true);
  assert.equal(hSessionMismatch.wizardLog.filter((e) => e.op === 'connect').length, 0);

  // Valid /status followed by failed /api/session drops cleanly to no-contact.
  const hBadSession = createHarness({
    fetch: (url) => {
      if (url === 'http://127.0.0.1:28417/status') {
        return Promise.resolve(okJsonResponse({ app: 'familiekilder-mcp', protocol: 2 }));
      }
      return Promise.resolve({ ok: false, status: 503, json: () => Promise.resolve({}) });
    },
    permissions: () => Promise.resolve(createFakePermissionStatus('prompt')),
  });
  hBadSession.elements['check-button'].click();
  await flushMicrotasks();
  assert.equal(hBadSession.elements['check-panel'].dataset.state, 'no-contact');
  assert.equal(hBadSession.elements['wizard-view'].hidden, true);

  // Missing setup.js controller must keep connect-view + direct link visible and wizard hidden.
  const hMissingScript = createHarness({
    fetch: defaultRemoteFetch('tok-ok'),
    permissions: () => Promise.resolve(createFakePermissionStatus('prompt')),
    missingWizardController: true,
  });
  hMissingScript.elements['check-button'].click();
  await flushMicrotasks();
  assert.equal(hMissingScript.elements['connect-view'].hidden, false);
  assert.equal(hMissingScript.elements['wizard-view'].hidden, true);
  assert.equal(hMissingScript.elements['check-panel'].dataset.state, 'no-contact');
  assert.ok(hMissingScript.elements['status-title'].textContent.includes('kunne ikke lastes'));
}

async function testEmbeddedFrameRefusesToConnect() {
  const h = createHarness({
    fetch: defaultRemoteFetch('tok-should-not-happen'),
    permissions: () => Promise.resolve(createFakePermissionStatus('granted')),
    embedded: true,
  });
  await flushMicrotasks();
  assert.equal(h.fetchCalls.length, 0);
  assert.equal(h.elements['check-panel'].dataset.state, 'embedded');
  assert.equal(h.elements['check-button'].hidden, true);
  assert.equal(h.elements['wizard-view'].hidden, true);
  h.elements['check-button'].click();
  await flushMicrotasks();
  assert.equal(h.fetchCalls.length, 0);
}

async function testTwoQuickClicks() {
  const first = createDeferred();
  const second = createDeferred();
  let callIndex = 0;
  const h = createHarness({
    fetch: () => {
      callIndex += 1;
      return callIndex === 1 ? first.promise : second.promise;
    },
    permissions: () => Promise.resolve(createFakePermissionStatus('prompt')),
  });

  h.elements['check-button'].click();
  assert.equal(h.fetchCalls.length, 1);
  assert.equal(h.fetchCalls[0].opts.signal.aborted, false);

  h.elements['check-button'].click();
  assert.equal(h.fetchCalls.length, 2);
  assert.equal(h.fetchCalls[0].opts.signal.aborted, true);
  assert.equal(h.fetchCalls[1].opts.signal.aborted, false);

  // Stale first attempt resolving with valid data must NOT update the page.
  first.resolve(okJsonResponse({ app: 'familiekilder-mcp', protocol: 2 }));
  await flushMicrotasks();
  assert.equal(h.elements['check-panel'].dataset.state, 'checking');

  // Second attempt fails -> page updates to no-contact.
  second.reject(new TypeError('Failed to fetch'));
  await flushMicrotasks();
  assert.equal(h.elements['check-panel'].dataset.state, 'no-contact');

  // Reverse: second attempt wins and connects, stale first attempt later rejects.
  const third = createDeferred();
  const fourth = createDeferred();
  let statusCalls = 0;
  const h2 = createHarness({
    fetch: (url) => {
      if (url === 'http://127.0.0.1:28417/api/session') {
        return Promise.resolve(okJsonResponse({ token: 'tok-win', protocol: 2 }));
      }
      statusCalls += 1;
      return statusCalls === 1 ? third.promise : fourth.promise;
    },
    permissions: () => Promise.resolve(createFakePermissionStatus('prompt')),
  });
  h2.elements['check-button'].click();
  h2.elements['check-button'].click();
  fourth.resolve(okJsonResponse({ app: 'familiekilder-mcp', protocol: 2 }));
  await flushMicrotasks();
  assert.equal(h2.elements['wizard-view'].hidden, false);
  third.reject(new TypeError('Late stale failure'));
  await flushMicrotasks();
  assert.equal(h2.elements['wizard-view'].hidden, false);
}

async function testDisconnectExpiredRefreshAndCloseLifecycle() {
  const permStatus = createFakePermissionStatus('denied');
  let mode = 'fail';
  let currentToken = 'tok-a';
  const h = createHarness({
    fetch: (url) => {
      if (mode !== 'ok') {
        return Promise.reject(new TypeError('Failed to fetch'));
      }
      if (url === 'http://127.0.0.1:28417/status') {
        return Promise.resolve(okJsonResponse({ app: 'familiekilder-mcp', protocol: 2 }));
      }
      if (url === 'http://127.0.0.1:28417/api/session') {
        return Promise.resolve(okJsonResponse({ token: currentToken, protocol: 2 }));
      }
      return Promise.reject(new Error(`Unexpected URL: ${url}`));
    },
    permissions: () => Promise.resolve(permStatus),
  });

  // First click: no contact + denied note.
  h.elements['check-button'].click();
  await flushMicrotasks();
  assert.equal(h.elements['check-panel'].dataset.state, 'no-contact');
  assert.equal(h.elements['status-denied'].hidden, false);

  // User allows permission and starts local wizard, then retries in the same tab.
  permStatus.setState('granted');
  mode = 'ok';
  h.elements['check-button'].click();
  assert.equal(h.elements['check-panel'].dataset.state, 'checking');
  assert.equal(h.elements['status-denied'].hidden, true);
  await flushMicrotasks();
  assert.equal(h.elements['wizard-view'].hidden, false);
  assert.equal(h.elements['connect-view'].hidden, true);

  // Expired token treats the changed process as a new connection (disconnect + fresh connect with notice).
  currentToken = 'tok-b';
  const renewed = await h.getWizardCallbacks().onExpired();
  assert.equal(renewed, true);
  assert.equal(h.elements['wizard-view'].hidden, false);
  const reconnectEntry = h.wizardLog.find((entry) => entry.op === 'connect' && entry.token === 'tok-b');
  assert.ok(reconnectEntry, 'onExpired must reconnect via wizard.connect()');
  assert.ok(reconnectEntry.notice && reconnectEntry.notice.includes('datamappen'));

  // Wizard stops while focus is inside wizard-view -> reveals connect-view and moves focus to check-button.
  mode = 'fail';
  h.document.activeElement = { _inWizard: true };
  await h.getWizardCallbacks().onDisconnect();
  await flushMicrotasks();
  assert.equal(h.elements['wizard-view'].hidden, true);
  assert.equal(h.elements['connect-view'].hidden, false);
  assert.equal(h.elements['check-panel'].dataset.state, 'no-contact');
  assert.ok(h.elements['status-detail'].textContent.includes('svarer ikke lenger'));
  assert.equal(h.document.activeElement, h.elements['check-button']);

  // Wizard starts again -> clicking Prøv igjen reconnects in the same tab.
  mode = 'ok';
  currentToken = 'tok-c';
  h.elements['check-button'].click();
  await flushMicrotasks();
  assert.equal(h.elements['wizard-view'].hidden, false);

  // Renewal with incompatible session protocol disconnects and shows local fallback.
  let sessionProtocol = 3;
  const hUpgrade = createHarness({
    fetch: (url) => {
      if (url === 'http://127.0.0.1:28417/status') {
        return Promise.resolve(okJsonResponse({ app: 'familiekilder-mcp', protocol: 2 }));
      }
      return Promise.resolve(okJsonResponse({ token: 'tok-up', protocol: sessionProtocol }));
    },
    permissions: () => Promise.resolve(createFakePermissionStatus('prompt')),
  });
  sessionProtocol = 2;
  hUpgrade.elements['check-button'].click();
  await flushMicrotasks();
  assert.equal(hUpgrade.elements['wizard-view'].hidden, false);
  sessionProtocol = 3;
  const upgradeResult = await hUpgrade.getWizardCallbacks().onExpired();
  assert.equal(upgradeResult, false);
  assert.equal(hUpgrade.elements['wizard-view'].hidden, true);
  assert.equal(hUpgrade.elements['connect-view'].hidden, false);
  assert.equal(hUpgrade.elements['check-panel'].dataset.state, 'incompatible');
  assert.equal(hUpgrade.elements['continue-link'].hidden, false);

  // Closing the wizard shows closed-view, and clicking reopen returns to connect-view.
  h.getWizardCallbacks().onClosed();
  assert.equal(h.elements['wizard-view'].hidden, true);
  assert.equal(h.elements['closed-view'].hidden, false);
  h.elements['reopen-button'].click();
  assert.equal(h.elements['closed-view'].hidden, true);
  assert.equal(h.elements['connect-view'].hidden, false);
  assert.equal(h.elements['check-panel'].dataset.state, 'idle');
}

async function testClipboardSuccessAndFailure() {
  // Clipboard success: plain text without backticks, one command per line.
  const hOk = createHarness({
    permissions: () => Promise.resolve(createFakePermissionStatus('prompt')),
    clipboard: () => Promise.resolve(),
  });
  hOk.elements['copy-message'].click();
  await flushMicrotasks();
  assert.equal(hOk.clipboardWrites.length, 1);
  assert.equal(hOk.clipboardWrites[0], AGENT_MESSAGE);
  assert.ok(!hOk.clipboardWrites[0].includes('`'));
  assert.equal(hOk.elements['copy-feedback'].hidden, false);
  assert.equal(hOk.elements['copy-feedback'].textContent, 'Kopiert.');

  // Clipboard rejects: falls back to selecting the text node contents.
  const hFail = createHarness({
    permissions: () => Promise.resolve(createFakePermissionStatus('prompt')),
    clipboard: () => Promise.reject(new Error('NotAllowedError')),
  });
  hFail.elements['copy-message'].click();
  await flushMicrotasks();
  assert.equal(hFail.selection.ranges.length, 1);
  assert.equal(hFail.selection.ranges[0].node.id, 'agent-message');
  assert.equal(hFail.elements['copy-feedback'].hidden, false);
  assert.equal(
    hFail.elements['copy-feedback'].textContent,
    'Merket. Kopier med Ctrl+C eller Cmd+C.',
  );

  // Missing clipboard API: also selects the text cleanly.
  const hMissing = createHarness({
    permissions: () => Promise.resolve(createFakePermissionStatus('prompt')),
    clipboard: null,
  });
  hMissing.elements['copy-message'].click();
  await flushMicrotasks();
  assert.equal(hMissing.selection.ranges.length, 1);
  assert.equal(hMissing.selection.ranges[0].node.id, 'agent-message');
}

async function testInstallPlatformTabsAndCopy() {
  // Non-Windows default selects macOS / Linux and copies install.sh command.
  const hUnix = createHarness({
    platform: 'MacIntel',
    permissions: () => Promise.resolve(createFakePermissionStatus('prompt')),
    clipboard: () => Promise.resolve(),
  });
  assert.equal(hUnix.elements['platform-tabs'].hidden, false);
  assert.equal(hUnix.elements['copy-install'].hidden, false);
  assert.equal(hUnix.elements['install-panel-unix'].hidden, false);
  assert.equal(hUnix.elements['install-panel-windows'].hidden, true);
  assert.equal(hUnix.elements['platform-unix'].getAttribute('aria-selected'), 'true');
  assert.equal(hUnix.elements['platform-windows'].getAttribute('aria-selected'), 'false');
  assert.equal(hUnix.elements['platform-unix'].getAttribute('tabindex'), '0');
  assert.equal(hUnix.elements['platform-windows'].getAttribute('tabindex'), '-1');

  // Keyboard navigation follows the WAI-ARIA tabs pattern (ArrowRight, Home, End).
  assert.equal(hUnix.elements['platform-unix'].dispatchKeydown('ArrowRight'), true);
  assert.equal(hUnix.elements['platform-windows'].getAttribute('aria-selected'), 'true');
  assert.equal(hUnix.elements['platform-windows'].getAttribute('tabindex'), '0');
  assert.equal(hUnix.elements['platform-unix'].getAttribute('tabindex'), '-1');
  assert.equal(hUnix.document.activeElement, hUnix.elements['platform-windows']);

  assert.equal(hUnix.elements['platform-windows'].dispatchKeydown('Home'), true);
  assert.equal(hUnix.elements['platform-unix'].getAttribute('aria-selected'), 'true');
  assert.equal(hUnix.document.activeElement, hUnix.elements['platform-unix']);

  assert.equal(hUnix.elements['platform-unix'].dispatchKeydown('End'), true);
  assert.equal(hUnix.elements['platform-windows'].getAttribute('aria-selected'), 'true');
  assert.equal(hUnix.document.activeElement, hUnix.elements['platform-windows']);

  hUnix.elements['platform-unix'].click();

  hUnix.elements['copy-install'].click();
  await flushMicrotasks();
  assert.equal(hUnix.clipboardWrites[0], INSTALL_COMMAND_UNIX);
  assert.equal(hUnix.elements['copy-install-feedback'].hidden, false);
  assert.equal(hUnix.elements['copy-install-feedback'].textContent, 'Kopiert.');

  // Switching to Windows hides Unix panel, clears feedback, and copies install.ps1 command.
  hUnix.elements['platform-windows'].click();
  assert.equal(hUnix.elements['install-panel-unix'].hidden, true);
  assert.equal(hUnix.elements['install-panel-windows'].hidden, false);
  assert.equal(hUnix.elements['copy-install-feedback'].hidden, true);
  assert.equal(hUnix.elements['platform-windows'].getAttribute('aria-selected'), 'true');

  hUnix.elements['copy-install'].click();
  await flushMicrotasks();
  assert.equal(hUnix.clipboardWrites[1], INSTALL_COMMAND_WINDOWS);
  assert.equal(hUnix.elements['copy-install-feedback'].hidden, false);

  // Windows platform auto-selects Windows tab and falls back to selection on clipboard error.
  const hWin = createHarness({
    platform: 'Win32',
    permissions: () => Promise.resolve(createFakePermissionStatus('prompt')),
    clipboard: () => Promise.reject(new Error('NotAllowedError')),
  });
  assert.equal(hWin.elements['install-panel-unix'].hidden, true);
  assert.equal(hWin.elements['install-panel-windows'].hidden, false);
  hWin.elements['copy-install'].click();
  await flushMicrotasks();
  assert.equal(hWin.selection.ranges.length, 1);
  assert.equal(hWin.selection.ranges[0].node.id, 'install-command-windows');
  assert.equal(
    hWin.elements['copy-install-feedback'].textContent,
    'Merket. Kopier med Ctrl+C eller Cmd+C.',
  );
}

async function testAutoReconnectShowsGreenContactAndNeste() {
  let serverUp = false;
  const h = createHarness({
    fetch: (url) => {
      if (!serverUp) {
        return Promise.reject(new TypeError('Failed to fetch'));
      }
      if (url === 'http://127.0.0.1:28417/status') {
        return Promise.resolve(okJsonResponse({ app: 'familiekilder-mcp', protocol: 2 }));
      }
      if (url === 'http://127.0.0.1:28417/api/session') {
        return Promise.resolve(okJsonResponse({ token: 'tok-reconnected', protocol: 2 }));
      }
      return Promise.reject(new Error(`Unexpected URL: ${url}`));
    },
    permissions: () => Promise.resolve(createFakePermissionStatus('granted')),
  });
  await flushMicrotasks();

  // Initial auto-check fails -> no-contact with background reconnect polling armed.
  assert.equal(h.elements['check-panel'].dataset.state, 'no-contact');
  assert.equal(h.elements['connect-view'].hidden, false);
  assert.equal(h.elements['wizard-view'].hidden, true);
  assert.equal(h.fetchCalls.length, 1);

  // Server still down after 1 s: poll fires silently without flashing checking.
  await h.advance(1000);
  assert.equal(h.fetchCalls.length, 2);
  assert.equal(h.elements['check-panel'].dataset.state, 'no-contact');

  // Local server starts -> next poll flips card to green contact with Neste button,
  // staying on connect-view until the user clicks Neste.
  serverUp = true;
  await h.advance(1000);
  assert.equal(h.fetchCalls.length, 3);
  assert.equal(h.elements['connect-view'].hidden, false);
  assert.equal(h.elements['wizard-view'].hidden, true);
  assert.equal(h.elements['check-panel'].dataset.state, 'contact');
  assert.equal(
    h.elements['status-title'].textContent,
    'Koblet til veiviseren',
  );
  assert.equal(h.elements['check-button'].textContent, 'Neste');
  assert.equal(h.elements['check-button'].className, 'primary');
  assert.equal(h.wizardLog.filter((e) => e.op === 'connect').length, 0);

  // If the server disappears before clicking Neste, health poll flips back to no-contact.
  serverUp = false;
  await h.advance(2000);
  assert.equal(h.elements['check-panel'].dataset.state, 'no-contact');
  assert.equal(h.elements['check-button'].textContent, 'Prøv igjen');

  // Returning focus triggers an immediate poll when the server comes back.
  serverUp = true;
  h.dispatchWindowEvent('focus');
  await flushMicrotasks();
  assert.equal(h.elements['check-panel'].dataset.state, 'contact');
  assert.equal(h.elements['check-button'].textContent, 'Neste');

  // Clicking Neste completes the handshake and enters the wizard view.
  h.elements['check-button'].click();
  await flushMicrotasks();
  assert.equal(h.elements['connect-view'].hidden, true);
  assert.equal(h.elements['wizard-view'].hidden, false);
  assert.equal(h.elements['check-panel'].dataset.state, 'connected');
  assert.equal(h.timers.size, 0);
  const connects = h.wizardLog.filter((e) => e.op === 'connect');
  assert.equal(connects.length, 1);
  assert.equal(connects[0].token, 'tok-reconnected');
}

async function testBackgroundPollGuardsPromptDeniedAndIncompatible() {
  // Permission 'prompt' in no-contact must never background-poll.
  const hPrompt = createHarness({
    fetch: () => Promise.reject(new TypeError('Failed to fetch')),
    permissions: () => Promise.resolve(createFakePermissionStatus('prompt')),
  });
  hPrompt.elements['check-button'].click();
  await flushMicrotasks();
  assert.equal(hPrompt.elements['check-panel'].dataset.state, 'no-contact');
  assert.equal(hPrompt.fetchCalls.length, 1);
  await hPrompt.advance(5000);
  assert.equal(hPrompt.fetchCalls.length, 1);
  assert.equal(hPrompt.timers.size, 0);

  // Permission switching to 'denied' during background polling stops polling without another fetch.
  const perm = createFakePermissionStatus('granted');
  const hDeniedLater = createHarness({
    fetch: () => Promise.reject(new TypeError('Failed to fetch')),
    permissions: () => Promise.resolve(perm),
  });
  await flushMicrotasks();
  assert.equal(hDeniedLater.elements['check-panel'].dataset.state, 'no-contact');
  assert.equal(hDeniedLater.elements['status-denied'].hidden, true);
  assert.equal(hDeniedLater.fetchCalls.length, 1);
  perm.setState('denied');
  await hDeniedLater.advance(1000);
  assert.equal(hDeniedLater.fetchCalls.length, 1);
  assert.equal(hDeniedLater.elements['status-denied'].hidden, false);
  assert.equal(hDeniedLater.timers.size, 0);

  // Permission returning from 'granted' to 'prompt' between polls sends zero further fetches.
  const permReset = createFakePermissionStatus('granted');
  const hPromptReset = createHarness({
    fetch: () => Promise.reject(new TypeError('Failed to fetch')),
    permissions: () => Promise.resolve(permReset),
  });
  await flushMicrotasks();
  assert.equal(hPromptReset.elements['check-panel'].dataset.state, 'no-contact');
  assert.equal(hPromptReset.fetchCalls.length, 1);
  permReset.setState('prompt');
  await hPromptReset.advance(5000);
  assert.equal(hPromptReset.fetchCalls.length, 1);
  assert.equal(hPromptReset.timers.size, 0);

  // Unknown/unsupported permission API never background-polls (explicit click path only).
  const hUnknownPerm = createHarness({
    fetch: () => Promise.reject(new TypeError('Failed to fetch')),
    permissions: null,
  });
  hUnknownPerm.elements['check-button'].click();
  await flushMicrotasks();
  assert.equal(hUnknownPerm.elements['check-panel'].dataset.state, 'no-contact');
  assert.equal(hUnknownPerm.fetchCalls.length, 1);
  await hUnknownPerm.advance(5000);
  assert.equal(hUnknownPerm.fetchCalls.length, 1);
  assert.equal(hUnknownPerm.timers.size, 0);

  // Hanging probe times out at 1500 ms and schedules retry from probe start (50 ms min delay).
  let pollAttempt = 0;
  const hCadence = createHarness({
    fetch: (_url, opts) => {
      pollAttempt += 1;
      if (pollAttempt === 1) {
        return Promise.reject(new TypeError('Failed to fetch'));
      }
      if (pollAttempt === 2) {
        return new Promise((_res, rej) => {
          opts.signal.addEventListener('abort', () => rej(new Error('Aborted')));
        });
      }
      return Promise.resolve(okJsonResponse({ app: 'familiekilder-mcp', protocol: 2 }));
    },
    permissions: () => Promise.resolve(createFakePermissionStatus('granted')),
  });
  await flushMicrotasks();
  assert.equal(hCadence.elements['check-panel'].dataset.state, 'no-contact');
  await hCadence.advance(1000); // starts hanging probe #2
  assert.equal(hCadence.fetchCalls.length, 2);
  await hCadence.advance(1500); // probe #2 aborts at 1500 ms; next retry scheduled in 50 ms
  assert.equal(hCadence.fetchCalls[1].opts.signal.aborted, true);
  assert.equal(hCadence.fetchCalls.length, 2);
  await hCadence.advance(50); // probe #3 fires promptly and flips to contact
  assert.equal(hCadence.fetchCalls.length, 3);
  assert.equal(hCadence.elements['check-panel'].dataset.state, 'contact');
  assert.equal(hCadence.elements['check-button'].textContent, 'Neste');

  // Failed /api/session after healthy /status shows local fallback and must NOT bounce back to green Neste.
  let failSession = true;
  const hBadHandshake = createHarness({
    fetch: (url) => {
      if (url === 'http://127.0.0.1:28417/status') {
        return Promise.resolve(okJsonResponse({ app: 'familiekilder-mcp', protocol: 2 }));
      }
      if (failSession) {
        return Promise.resolve({ ok: false, status: 503, json: () => Promise.resolve({}) });
      }
      return Promise.resolve(okJsonResponse({ token: 'tok-recovered', protocol: 2 }));
    },
    permissions: () => Promise.resolve(createFakePermissionStatus('granted')),
  });
  await flushMicrotasks();
  assert.equal(hBadHandshake.elements['check-panel'].dataset.state, 'no-contact');
  assert.equal(hBadHandshake.elements['continue-link'].hidden, false);
  assert.equal(hBadHandshake.elements['check-button'].textContent, 'Prøv igjen');
  assert.equal(hBadHandshake.timers.size, 0);
  await hBadHandshake.advance(5000);
  assert.equal(hBadHandshake.elements['check-panel'].dataset.state, 'no-contact');
  assert.equal(hBadHandshake.elements['check-button'].textContent, 'Prøv igjen');
  failSession = false;
  hBadHandshake.elements['check-button'].click();
  await flushMicrotasks();
  assert.equal(hBadHandshake.elements['wizard-view'].hidden, false);

  // Background poll seeing legacy protocol 1 switches to incompatible and stops polling.
  let legacyUp = false;
  const hLegacy = createHarness({
    fetch: () =>
      legacyUp
        ? Promise.resolve(okJsonResponse({ app: 'familiekilder-mcp', protocol: 1 }))
        : Promise.reject(new TypeError('Failed to fetch')),
    permissions: () => Promise.resolve(createFakePermissionStatus('granted')),
  });
  await flushMicrotasks();
  assert.equal(hLegacy.elements['check-panel'].dataset.state, 'no-contact');
  legacyUp = true;
  await hLegacy.advance(1000);
  assert.equal(hLegacy.elements['check-panel'].dataset.state, 'incompatible');
  assert.equal(hLegacy.elements['continue-link'].hidden, false);
  assert.equal(hLegacy.timers.size, 0);

  // visibilitychange to visible also triggers immediate poll.
  let visUp = false;
  const hVis = createHarness({
    fetch: () =>
      visUp
        ? Promise.resolve(okJsonResponse({ app: 'familiekilder-mcp', protocol: 2 }))
        : Promise.reject(new TypeError('Failed to fetch')),
    permissions: () => Promise.resolve(createFakePermissionStatus('granted')),
  });
  await flushMicrotasks();
  assert.equal(hVis.elements['check-panel'].dataset.state, 'no-contact');
  visUp = true;
  hVis.document.visibilityState = 'visible';
  hVis.document.dispatchEvent('visibilitychange');
  await flushMicrotasks();
  assert.equal(hVis.elements['check-panel'].dataset.state, 'contact');
  assert.equal(hVis.elements['check-button'].textContent, 'Neste');
}

async function main() {
  const cases = [
    testIdleClickAndFullHandshake,
    testAutoConnectWhenAlreadyGranted,
    testDeniedPermission,
    testPromptToGrantedToHang,
    testPromptToDenied,
    testUnsupportedPermissionsAndFallback,
    testTimeoutWhenGranted,
    testForeignInvalidAndIncompatibleResponses,
    testEmbeddedFrameRefusesToConnect,
    testTwoQuickClicks,
    testDisconnectExpiredRefreshAndCloseLifecycle,
    testClipboardSuccessAndFailure,
    testInstallPlatformTabsAndCopy,
    testAutoReconnectShowsGreenContactAndNeste,
    testBackgroundPollGuardsPromptDeniedAndIncompatible,
  ];
  for (const testCase of cases) {
    await testCase();
  }
  process.stdout.write(`ok ${cases.length}\n`);
}

main().catch((error) => {
  process.stderr.write(`${error && error.stack ? error.stack : String(error)}\n`);
  process.exit(1);
});
"""


class SetupPageStateMachineTests(unittest.TestCase):
    def test_state_machine_in_node_vm(self) -> None:
        node = shutil.which("node")
        if node is None:
            if os.environ.get("FAMILIEKILDER_REQUIRE_NODE") == "1":
                self.fail("node is required when FAMILIEKILDER_REQUIRE_NODE=1")
            self.skipTest("node is not installed")

        result = subprocess.run(
            [node, "-", str(SETUP_HTML), str(SETUP_JS)],
            input=NODE_HARNESS,
            capture_output=True,
            encoding="utf-8",
            timeout=30,
        )
        self.assertEqual(
            result.returncode,
            0,
            f"Node state-machine harness failed:\nSTDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}",
        )
        self.assertIn("ok 15", result.stdout)


if __name__ == "__main__":
    unittest.main()
