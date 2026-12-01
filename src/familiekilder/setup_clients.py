"""Register a local read-only server without replacing other client settings."""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import stat
import sys
import tempfile

import tomlkit

NAME = "familiekilder-mcp"

# Every local client the wizard registers with, in the order it shows them.
CLIENT_NAMES = {
    "claude": "Claude Desktop",
    "claude-code": "Claude Code",
    "codex": "ChatGPT / Codex",
}
_JSON_CLIENTS = {"claude", "claude-code"}
# ~/.claude.json also holds Claude Code's history and grows past 1 MB.
_MAX_CONFIG_BYTES = 16 * 1024 * 1024
_ATTEMPTS = 3


class ClientSetupError(ValueError):
    pass


class _ChangedMeanwhile(ClientSetupError):
    pass


def server_entry(root: Path) -> dict:
    # Keep the venv path: resolving its Python symlink would leave the venv.
    # -I keeps the client's working directory off sys.path, so a project folder
    # with its own familiekilder.py cannot replace the installed package.
    return {"command": sys.executable,
            "args": ["-I", "-m", "familiekilder", "--root", str(root), "mcp", "serve"]}


def config_path(client: str, home: Path, platform: str | None = None) -> Path:
    """Where each client reads local MCP servers.

    Claude Desktop: the paths in the MCP documentation for macOS, Windows and
    Linux. Claude Code keeps user-scoped servers in ~/.claude.json, which is
    also where «claude mcp add --scope user» writes. ChatGPT, Codex CLI and the
    Codex IDE extension share ~/.codex/config.toml on every platform.
    """

    platform = sys.platform if platform is None else platform
    if client == "claude":
        if platform == "darwin":
            return home / "Library/Application Support/Claude/claude_desktop_config.json"
        if platform == "win32":
            return home / "AppData/Roaming/Claude/claude_desktop_config.json"
        return home / ".config/Claude/claude_desktop_config.json"
    if client == "claude-code":
        return home / ".claude.json"
    if client == "codex":
        return home / ".codex/config.toml"
    raise ClientSetupError("Ukjent AI-app.")


def detected(client: str, home: Path, platform: str | None = None) -> bool:
    """Whether the client has been used on this computer.

    Each client creates its folder or file on first start. The wizard only
    writes to clients it finds, so it leaves no files for apps that are not
    installed.
    """

    if client == "claude":
        return config_path(client, home, platform).parent.is_dir()
    if client == "claude-code":
        return (home / ".claude.json").is_file() or (home / ".claude").is_dir()
    if client == "codex":
        return (home / ".codex").is_dir()
    raise ClientSetupError("Ukjent AI-app.")


def _is_link_or_reparse(path: Path) -> bool:
    if path.is_symlink():
        return True
    is_junction = getattr(path, "is_junction", None)
    if callable(is_junction) and is_junction():
        return True
    try:
        metadata = path.lstat()
    except FileNotFoundError:
        return False
    attributes = getattr(metadata, "st_file_attributes", 0)
    return bool(attributes & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))


def _check_path_boundary(path: Path, home: Path) -> None:
    if not path.is_relative_to(home):
        raise ClientSetupError("Konfigurasjonen må ligge i hjemmemappen.")
    for parent in (path, *path.parents):
        if _is_link_or_reparse(parent):
            raise ClientSetupError("Konfigurasjonsstien inneholder en symbolsk lenke.")
        if parent == home:
            break


def _read(path: Path, home: Path) -> str:
    _check_path_boundary(path, home)
    try:
        descriptor = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    except FileNotFoundError:
        return ""
    try:
        metadata = os.fstat(descriptor)
        # Windows has no owner ID or group bits here; its profile folder is private.
        posix = hasattr(os, "geteuid")
        reparse = bool(
            getattr(metadata, "st_file_attributes", 0)
            & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
        )
        if (
            not stat.S_ISREG(metadata.st_mode)
            or reparse
            or metadata.st_size > _MAX_CONFIG_BYTES
            or (posix and (metadata.st_uid != os.geteuid() or metadata.st_mode & 0o022))
        ):
            raise ClientSetupError("Konfigurasjonsfilen har utrygg type, eier eller tilgang.")
        with os.fdopen(descriptor, "r", encoding="utf-8") as stream:
            descriptor = -1
            return stream.read(_MAX_CONFIG_BYTES + 1)
    finally:
        if descriptor >= 0:
            os.close(descriptor)


def _document(client: str, content: str):
    try:
        document = json.loads(content or "{}") if client in _JSON_CLIENTS else tomlkit.parse(content)
        if not isinstance(document, dict):
            raise ValueError
        return document
    except (ValueError, TypeError):
        raise ClientSetupError("Konfigurasjonen kan ikke leses. Den er ikke endret.") from None


def client_state(client: str, root: Path, home: Path) -> dict:
    """Whether the client starts this installation with this data root.

    ``present`` is true whenever a familiekilder-mcp entry exists in the table
    (including disabled entries). ``registered`` is true only for an active
    entry, even one that starts another installation or data root;
    ``configured`` only for this one.
    """

    try:
        document = _document(client, _read(config_path(client, home), home))
        table = document.get("mcpServers" if client in _JSON_CLIENTS else "mcp_servers", {})
        if not isinstance(table, dict):
            raise TypeError
        present = NAME in table
        entry = table.get(NAME, {})
        if not isinstance(entry, dict):
            raise TypeError
        expected = server_entry(root)
        active = entry.get("enabled", True) is not False and entry.get("disabled", False) is not True
        registered = present and active
        return {
            "id": client,
            "configured": registered and all(entry.get(k) == v for k, v in expected.items()),
            "registered": registered,
            "present": present,
            "detected": detected(client, home),
            "error": False,
        }
    except (ClientSetupError, OSError, ValueError, AttributeError, TypeError):
        return {
            "id": client,
            "configured": False,
            "registered": False,
            "present": False,
            "detected": _safe_detected(client, home),
            "error": True,
        }


def _safe_detected(client: str, home: Path) -> bool:
    try:
        return detected(client, home)
    except (ClientSetupError, OSError):
        return False


def install_clients(root: Path, home: Path) -> dict[str, str]:
    """Register with every client found on this computer.

    Returns the error for each client that could not be registered; the others
    are registered even when one fails. A client that already starts this
    installation is left alone, so its file is not rewritten. A client that
    rewrites its file while we write ours, as Claude Code does with
    ~/.claude.json, gets new attempts.
    """

    errors = {}
    for client in CLIENT_NAMES:
        if not _safe_detected(client, home) or client_state(client, root, home)["configured"]:
            continue
        try:
            install_client(client, root, home)
        except (ClientSetupError, OSError) as error:
            errors[client] = (
                str(error) if isinstance(error, ClientSetupError) else "Filen kunne ikke skrives."
            )
    return errors


def _write_config(client: str, path: Path, home: Path, before: str, document) -> None:
    content = _serialize(client, document)
    # Validate before touching the existing file. No copies of unrelated secrets.
    _document(client, content)
    _check_path_boundary(path, home)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    _check_path_boundary(path, home)
    descriptor, temporary = tempfile.mkstemp(prefix=".mcp-setup-", dir=path.parent)
    try:
        if hasattr(os, "fchmod"):
            os.fchmod(descriptor, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        # Check as late as possible, so a save by the client itself between
        # our read and our write is not lost. Claude Code offers no lock we
        # can share; the window left is the time between this read and the
        # replace.
        if _read(path, home) != before:
            raise _ChangedMeanwhile("Konfigurasjonen ble endret av et annet program. Prøv igjen.")
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def _update_client(client: str, home: Path, mutate) -> None:
    path = config_path(client, home)
    for attempt in range(_ATTEMPTS):
        before = _read(path, home)
        document = _document(client, before)
        if not mutate(before, document):
            return
        try:
            _write_config(client, path, home, before, document)
            return
        except _ChangedMeanwhile:
            if attempt == _ATTEMPTS - 1:
                raise


def install_client(client: str, root: Path, home: Path) -> None:
    key = "mcpServers" if client in _JSON_CLIENTS else "mcp_servers"

    def mutate(_before: str, document) -> bool:
        table = document.setdefault(key, {})
        if not isinstance(table, dict):
            raise ClientSetupError("Listen over MCP-servere er ugyldig. Filen er ikke endret.")
        entry = table.setdefault(NAME, {})
        if not isinstance(entry, dict):
            raise ClientSetupError("Den eksisterende koblingen er ugyldig. Filen er ikke endret.")
        for field in ("url", "type", "bearer_token_env_var", "http_headers", "env_http_headers", "oauth", "auth"):
            entry.pop(field, None)
        entry.update(server_entry(root))
        if client == "codex":
            entry["enabled"] = True
        else:
            entry.pop("disabled", None)
        if client == "claude-code":
            # As «claude mcp add» writes it.
            entry["type"] = "stdio"
        return True

    _update_client(client, home, mutate)


def uninstall_client(client: str, home: Path) -> None:
    """Remove familiekilder-mcp from a client's config without touching other settings."""

    key = "mcpServers" if client in _JSON_CLIENTS else "mcp_servers"

    def mutate(before: str, document) -> bool:
        if not before:
            return False
        table = document.get(key)
        if table is None:
            return False
        if not isinstance(table, dict):
            raise ClientSetupError("Listen over MCP-servere er ugyldig. Filen er ikke endret.")
        if NAME not in table:
            return False
        del table[NAME]
        if client not in _JSON_CLIENTS and len(table) == 0:
            del document[key]
        return True

    _update_client(client, home, mutate)


def _serialize(client: str, document) -> str:
    """The new file, small enough for _read to accept it again."""

    if client not in _JSON_CLIENTS:
        content = tomlkit.dumps(document)
    else:
        content = json.dumps(document, ensure_ascii=False, indent=2) + "\n"
        if len(content.encode("utf-8")) > _MAX_CONFIG_BYTES:
            # A large compact file would grow past the limit when indented.
            content = json.dumps(document, ensure_ascii=False, separators=(",", ":")) + "\n"
    if len(content.encode("utf-8")) > _MAX_CONFIG_BYTES:
        raise ClientSetupError("Konfigurasjonen er for stor. Filen er ikke endret.")
    return content


async def check_connection(root: Path) -> dict:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    entry = server_entry(root)
    parameters = StdioServerParameters(command=entry["command"], args=entry["args"])
    async with asyncio.timeout(25):
        async with stdio_client(parameters) as (read, write):
            async with ClientSession(read, write) as session:
                handshake = await session.initialize()
                tools = await session.list_tools()
                if (handshake.server_info.name != NAME
                        or any(not tool.annotations or not tool.annotations.read_only_hint for tool in tools.tools)):
                    raise ClientSetupError("Serveren tilbyr ikke bare leseverktøy.")
                result = await session.call_tool("family_connections", {})
                if result.is_error:
                    raise ClientSetupError("Serveren kunne ikke lese lokal tilkoblingsstatus.")
                json.loads(result.content[0].text)
                return {"tools": len(tools.tools), "version": handshake.server_info.version}
