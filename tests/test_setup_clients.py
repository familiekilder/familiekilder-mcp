from __future__ import annotations

import json
import os
from pathlib import Path
import stat
import tempfile
import unittest
import unittest.mock

import tomlkit

from familiekilder import setup_clients
from familiekilder.setup_clients import (
    ClientSetupError,
    client_state,
    config_path,
    detected,
    install_client,
    install_clients,
    server_entry,
    uninstall_client,
)


class ClientRegistrationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.home = Path(self.temporary.name)
        self.root = self.home / "profile"

    def test_server_ignores_a_familiekilder_module_in_the_working_directory(self):
        entry = server_entry(self.root)
        self.assertEqual(entry["args"][:3], ["-I", "-m", "familiekilder"])
        project = self.home / "project"
        project.mkdir()
        (project / "familiekilder.py").write_text(
            "raise SystemExit('shadow module ran')\n", encoding="utf-8"
        )
        import subprocess

        result = subprocess.run(
            [entry["command"], "-I", "-m", "familiekilder", "--version"],
            # Python writes to a pipe in the system's encoding.
            cwd=project, capture_output=True, text=True, encoding="locale", timeout=60,
        )
        self.assertNotIn("shadow module ran", result.stdout + result.stderr)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_claude_preserves_other_servers_and_settings(self):
        path = config_path("claude", self.home)
        path.parent.mkdir(parents=True)
        original = {"mcpServers": {"other": {"command": "fictional", "env": {"TOKEN": "not-a-real-token"}}}, "preferences": {"theme": "dark"}}
        path.write_text(json.dumps(original), encoding="utf-8")
        install_client("claude", self.root, self.home)
        result = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(result["mcpServers"]["other"], original["mcpServers"]["other"])
        self.assertEqual(result["preferences"], original["preferences"])
        self.assertTrue(client_state("claude", self.root, self.home)["configured"])
        if os.name != "nt":
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        once = path.read_bytes()
        install_client("claude", self.root, self.home)
        self.assertEqual(path.read_bytes(), once)

    def test_codex_preserves_comments_and_other_servers(self):
        path = config_path("codex", self.home)
        path.parent.mkdir()
        path.write_text(
            '# Keep this comment\nmodel = "fictional"\n[mcp_servers.other]\ncommand = "other"\n',
            encoding="utf-8",
        )
        install_client("codex", self.root, self.home)
        document = tomlkit.parse(path.read_text(encoding="utf-8"))
        self.assertEqual(document["model"], "fictional")
        self.assertEqual(document["mcp_servers"]["other"]["command"], "other")
        self.assertIn("# Keep this comment", path.read_text(encoding="utf-8"))
        self.assertTrue(client_state("codex", self.root, self.home)["configured"])
        install_client("codex", self.root, self.home)
        self.assertTrue(client_state("codex", self.root, self.home)["configured"])

    def test_claude_code_keeps_history_and_writes_a_stdio_entry(self):
        path = config_path("claude-code", self.home)
        # Claude Code's own file holds much more than servers, often over 1 MB.
        original = {
            "numStartups": 7,
            "projects": {"/fiktiv": {"history": ["x" * 1000] * 1500}},
            "mcpServers": {"other": {"type": "stdio", "command": "fictional", "args": [], "env": {}}},
        }
        path.write_text(json.dumps(original), encoding="utf-8")
        self.assertGreater(path.stat().st_size, 1024 * 1024)
        install_client("claude-code", self.root, self.home)
        result = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(result["projects"], original["projects"])
        self.assertEqual(result["numStartups"], 7)
        self.assertEqual(result["mcpServers"]["other"], original["mcpServers"]["other"])
        self.assertEqual(result["mcpServers"]["familiekilder-mcp"], {"type": "stdio", **server_entry(self.root)})
        self.assertTrue(client_state("claude-code", self.root, self.home)["configured"])

    def test_only_clients_found_on_the_computer_are_registered(self):
        self.assertEqual(install_clients(self.root, self.home), {})
        self.assertEqual(list(self.home.iterdir()), [])
        (self.home / ".codex").mkdir()
        (self.home / ".claude").mkdir()
        self.assertEqual(install_clients(self.root, self.home), {})
        self.assertTrue(client_state("codex", self.root, self.home)["configured"])
        self.assertTrue(client_state("claude-code", self.root, self.home)["configured"])
        desktop = client_state("claude", self.root, self.home)
        self.assertEqual((desktop["detected"], desktop["configured"]), (False, False))
        self.assertFalse(config_path("claude", self.home).parent.exists())

    def test_detection_per_client(self):
        for client in ("claude", "claude-code", "codex"):
            self.assertFalse(detected(client, self.home))
        config_path("claude", self.home).parent.mkdir(parents=True)
        self.assertTrue(detected("claude", self.home))
        (self.home / ".claude.json").write_text("{}", encoding="utf-8")
        self.assertTrue(detected("claude-code", self.home))
        (self.home / ".codex").mkdir()
        self.assertTrue(detected("codex", self.home))

    def test_one_broken_client_does_not_stop_the_others(self):
        (self.home / ".codex").mkdir()
        claude_code = config_path("claude-code", self.home)
        claude_code.write_text('{"broken":', encoding="utf-8")
        errors = install_clients(self.root, self.home)
        self.assertEqual(list(errors), ["claude-code"])
        self.assertEqual(claude_code.read_text(encoding="utf-8"), '{"broken":')
        self.assertTrue(client_state("codex", self.root, self.home)["configured"])

    def test_a_client_rewriting_its_file_meanwhile_gets_new_attempts(self):
        path = config_path("claude-code", self.home)
        path.write_text('{"numStartups": 1}', encoding="utf-8")
        real_read = setup_clients._read
        saved = []

        def read(target, home):
            if not saved and any(target.parent.glob(".mcp-setup-*")):
                # Claude Code saves while our new file is being written.
                saved.append(True)
                target.write_text('{"numStartups": 2}', encoding="utf-8")
            return real_read(target, home)

        with unittest.mock.patch.object(setup_clients, "_read", read):
            self.assertEqual(install_clients(self.root, self.home), {})
        self.assertEqual(saved, [True])
        result = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(result["numStartups"], 2)
        self.assertIn("familiekilder-mcp", result["mcpServers"])

    def test_a_client_that_already_starts_this_installation_is_not_rewritten(self):
        (self.home / ".codex").mkdir()
        install_client("codex", self.root, self.home)
        codex = config_path("codex", self.home)
        before = codex.read_bytes()
        (self.home / ".claude").mkdir()
        with unittest.mock.patch.object(setup_clients, "install_client", wraps=install_client) as spy:
            self.assertEqual(install_clients(self.root, self.home), {})
        self.assertEqual([call.args[0] for call in spy.call_args_list], ["claude-code"])
        self.assertEqual(codex.read_bytes(), before)

    def test_a_large_compact_file_stays_readable(self):
        path = config_path("claude-code", self.home)
        rows = [{"a": 1, "b": [1, 2, 3]}] * 25000
        compact = json.dumps({"projects": {"/fiktiv": {"rows": rows}}}, separators=(",", ":"))
        path.write_text(compact, encoding="utf-8")
        indented = len(json.dumps({"projects": {"/fiktiv": {"rows": rows}}}, indent=2))
        with unittest.mock.patch.object(setup_clients, "_MAX_CONFIG_BYTES", len(compact) + 4096):
            self.assertGreater(indented, setup_clients._MAX_CONFIG_BYTES)
            install_client("claude-code", self.root, self.home)
            self.assertTrue(client_state("claude-code", self.root, self.home)["configured"])
            self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["projects"]["/fiktiv"]["rows"], rows)
        with unittest.mock.patch.object(setup_clients, "_MAX_CONFIG_BYTES", len(compact)):
            before = path.read_bytes()
            with self.assertRaises(ClientSetupError):
                install_client("claude-code", self.root / "annen", self.home)
            self.assertEqual(path.read_bytes(), before)

    def test_malformed_config_is_not_overwritten(self):
        for client, text in (("claude", '{"broken":'), ("claude-code", '{"broken":'), ("codex", "broken = [")):
            with self.subTest(client=client):
                path = config_path(client, self.home)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8")
                with self.assertRaises(ClientSetupError):
                    install_client(client, self.root, self.home)
                self.assertEqual(path.read_text(encoding="utf-8"), text)

    def test_claude_desktop_path_per_platform(self):
        home = Path("/home/oppdiktet")
        self.assertEqual(
            config_path("claude", home, "darwin"),
            home / "Library/Application Support/Claude/claude_desktop_config.json",
        )
        self.assertEqual(
            config_path("claude", home, "win32"),
            home / "AppData/Roaming/Claude/claude_desktop_config.json",
        )
        self.assertEqual(
            config_path("claude", home, "linux"),
            home / ".config/Claude/claude_desktop_config.json",
        )
        for platform in ("darwin", "win32", "linux"):
            self.assertEqual(config_path("codex", home, platform), home / ".codex/config.toml")
            self.assertEqual(config_path("claude-code", home, platform), home / ".claude.json")

    def test_symlink_is_rejected(self):
        path = config_path("codex", self.home)
        path.parent.mkdir()
        target = self.home / "outside.toml"
        target.write_text('model = "fictional"\n', encoding="utf-8")
        try:
            path.symlink_to(target)
        except (NotImplementedError, OSError):
            self.skipTest("symbolske lenker støttes ikke")
        with self.assertRaises(ClientSetupError):
            install_client("codex", self.root, self.home)
        with self.assertRaises(ClientSetupError):
            uninstall_client("codex", self.home)
        self.assertEqual(target.read_text(encoding="utf-8"), 'model = "fictional"\n')

    def test_windows_junction_reparse_point_parent_is_rejected(self):
        path = config_path("codex", self.home)
        path.parent.mkdir()
        path.write_text('model = "fictional"\n', encoding="utf-8")
        real_lstat = Path.lstat
        reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)

        class FakeStat:
            def __init__(self, wrapped):
                self._wrapped = wrapped
                self.st_file_attributes = reparse_flag

            def __getattr__(self, name):
                return getattr(self._wrapped, name)

        def fake_lstat(candidate: Path):
            result = real_lstat(candidate)
            if candidate == path.parent:
                return FakeStat(result)
            return result

        with unittest.mock.patch.object(Path, "lstat", fake_lstat):
            with self.assertRaises(ClientSetupError):
                install_client("codex", self.root, self.home)
            with self.assertRaises(ClientSetupError):
                uninstall_client("codex", self.home)
        self.assertEqual(path.read_text(encoding="utf-8"), 'model = "fictional"\n')

    def test_disabled_entry_reports_present_and_can_be_uninstalled(self):
        codex_path = config_path("codex", self.home)
        codex_path.parent.mkdir()
        codex_path.write_text(
            '[mcp_servers.familiekilder-mcp]\ncommand = "python"\nargs = []\nenabled = false\n',
            encoding="utf-8",
        )
        state = client_state("codex", self.root, self.home)
        self.assertEqual(
            (state["detected"], state["present"], state["registered"], state["configured"]),
            (True, True, False, False),
        )
        uninstall_client("codex", self.home)
        after = client_state("codex", self.root, self.home)
        self.assertEqual(
            (after["detected"], after["present"], after["registered"], after["configured"]),
            (True, False, False, False),
        )

        claude_path = config_path("claude", self.home)
        claude_path.parent.mkdir(parents=True)
        claude_path.write_text(
            json.dumps({"mcpServers": {"familiekilder-mcp": {"command": "python", "disabled": True}}}),
            encoding="utf-8",
        )
        claude_state = client_state("claude", self.root, self.home)
        self.assertEqual(
            (claude_state["present"], claude_state["registered"], claude_state["configured"]),
            (True, False, False),
        )
        uninstall_client("claude", self.home)
        self.assertFalse(client_state("claude", self.root, self.home)["present"])

    def test_uninstall_claude_and_claude_code_preserves_other_servers_and_settings(self):
        for client in ("claude", "claude-code"):
            with self.subTest(client=client):
                path = config_path(client, self.home)
                path.parent.mkdir(parents=True, exist_ok=True)
                original = {
                    "mcpServers": {"other": {"command": "fictional", "args": []}},
                    "preferences": {"theme": "dark"},
                }
                path.write_text(json.dumps(original), encoding="utf-8")
                install_client(client, self.root, self.home)
                self.assertTrue(client_state(client, self.root, self.home)["configured"])

                uninstall_client(client, self.home)
                result = json.loads(path.read_text(encoding="utf-8"))
                self.assertNotIn("familiekilder-mcp", result["mcpServers"])
                self.assertEqual(result["mcpServers"]["other"], original["mcpServers"]["other"])
                self.assertEqual(result["preferences"], original["preferences"])
                state = client_state(client, self.root, self.home)
                self.assertEqual((state["detected"], state["registered"], state["configured"]), (True, False, False))

    def test_uninstall_codex_preserves_comments_and_cleans_empty_table(self):
        path = config_path("codex", self.home)
        path.parent.mkdir()
        path.write_text(
            '# Keep this comment\nmodel = "fictional"\n[mcp_servers.other]\ncommand = "other"\n',
            encoding="utf-8",
        )
        install_client("codex", self.root, self.home)
        self.assertTrue(client_state("codex", self.root, self.home)["configured"])

        uninstall_client("codex", self.home)
        text = path.read_text(encoding="utf-8")
        document = tomlkit.parse(text)
        self.assertIn("# Keep this comment", text)
        self.assertEqual(document["model"], "fictional")
        self.assertEqual(document["mcp_servers"]["other"]["command"], "other")
        self.assertNotIn("familiekilder-mcp", document["mcp_servers"])
        self.assertFalse(client_state("codex", self.root, self.home)["registered"])

        # Removing the last MCP server also removes the empty [mcp_servers] table.
        path.write_text('# Only comment\nmodel = "fictional"\n', encoding="utf-8")
        install_client("codex", self.root, self.home)
        uninstall_client("codex", self.home)
        text = path.read_text(encoding="utf-8")
        document = tomlkit.parse(text)
        self.assertIn("# Only comment", text)
        self.assertEqual(document["model"], "fictional")
        self.assertNotIn("mcp_servers", document)

    def test_uninstall_when_missing_or_absent_does_not_create_or_rewrite_file(self):
        for client in ("claude", "claude-code", "codex"):
            with self.subTest(missing=client):
                uninstall_client(client, self.home)
                self.assertFalse(config_path(client, self.home).exists())
        self.assertEqual(list(self.home.iterdir()), [])

        path = config_path("claude-code", self.home)
        raw = '{"numStartups": 3, "mcpServers": {"other": {"command": "fictional"}}}'
        path.write_text(raw, encoding="utf-8")
        uninstall_client("claude-code", self.home)
        self.assertEqual(path.read_text(encoding="utf-8"), raw)

    def test_uninstall_removes_registration_pointing_to_another_root(self):
        other_root = self.home / "other-profile"
        install_client("codex", other_root, self.home)
        state = client_state("codex", self.root, self.home)
        self.assertEqual((state["registered"], state["configured"]), (True, False))

        uninstall_client("codex", self.home)
        state = client_state("codex", self.root, self.home)
        self.assertEqual((state["registered"], state["configured"]), (False, False))

    def test_uninstall_rejects_malformed_config_and_retries_concurrent_rewrite(self):
        path = config_path("claude-code", self.home)
        path.write_text('{"broken":', encoding="utf-8")
        with self.assertRaises(ClientSetupError):
            uninstall_client("claude-code", self.home)
        self.assertEqual(path.read_text(encoding="utf-8"), '{"broken":')

        path.write_text('{"numStartups": 1}', encoding="utf-8")
        install_client("claude-code", self.root, self.home)
        real_read = setup_clients._read
        rewritten = []

        def read(target, home):
            if not rewritten and any(target.parent.glob(".mcp-setup-*")):
                rewritten.append(True)
                data = json.loads(real_read(target, home))
                data["numStartups"] = 2
                target.write_text(json.dumps(data), encoding="utf-8")
            return real_read(target, home)

        with unittest.mock.patch.object(setup_clients, "_read", read):
            uninstall_client("claude-code", self.home)
        self.assertEqual(rewritten, [True])
        result = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(result["numStartups"], 2)
        self.assertNotIn("familiekilder-mcp", result["mcpServers"])


if __name__ == "__main__":
    unittest.main()
