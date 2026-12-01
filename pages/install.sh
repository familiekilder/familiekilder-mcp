#!/bin/sh
# Install familiekilder-mcp into ./familiekilder-mcp and open the local setup wizard.
# Usage: s=$(curl -fsSL https://familiekilder.github.io/familiekilder-mcp/install.sh) && sh -c "$s"

set -eu

TARGET_NAME="familiekilder-mcp"
DEFAULT_ARCHIVE_URL="https://github.com/familiekilder/familiekilder-mcp/archive/refs/heads/main.tar.gz"
STAGE_DIR=""

fail() {
  printf 'familiekilder-mcp-oppsett: %s\n' "$1" >&2
  exit 1
}

cleanup() {
  if [ -n "$STAGE_DIR" ] && [ -d "$STAGE_DIR" ]; then
    rm -rf "$STAGE_DIR"
  fi
}

is_python_311_or_newer() {
  cand="$1"
  if [ "$(uname -s)" = "Darwin" ] && [ "$cand" = "/usr/bin/python3" ]; then
    if ! xcode-select -p >/dev/null 2>&1; then
      return 1
    fi
  fi
  "$cand" -I -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)' >/dev/null 2>&1
}

has_venv_support() {
  "$1" -I -c 'import venv, ensurepip' >/dev/null 2>&1
}

find_python() {
  if [ -n "${FAMILIEKILDER_PYTHON:-}" ]; then
    if [ -x "$FAMILIEKILDER_PYTHON" ] || command -v "$FAMILIEKILDER_PYTHON" >/dev/null 2>&1; then
      if is_python_311_or_newer "$FAMILIEKILDER_PYTHON"; then
        printf '%s\n' "$FAMILIEKILDER_PYTHON"
        return 0
      fi
    fi
    return 1
  fi

  # The first Python 3.11+ that can create a venv wins. One without venv support is
  # returned only when no other is found, so check_venv_support can say what to install.
  first_without_venv=""
  candidates=""
  for name in python3 python3.14 python3.13 python3.12 python3.11 python; do
    if cand="$(command -v "$name" 2>/dev/null)"; then
      candidates="$candidates
$cand"
    fi
  done
  if [ "$(uname -s)" = "Darwin" ]; then
    for cand in /opt/homebrew/bin/python3 /usr/local/bin/python3; do
      if [ -x "$cand" ]; then
        candidates="$candidates
$cand"
      fi
    done
  fi

  old_ifs="$IFS"
  IFS='
'
  for cand in $candidates; do
    IFS="$old_ifs"
    if is_python_311_or_newer "$cand"; then
      if has_venv_support "$cand"; then
        printf '%s\n' "$cand"
        return 0
      fi
      if [ -z "$first_without_venv" ]; then
        first_without_venv="$cand"
      fi
    fi
  done
  IFS="$old_ifs"

  if [ -n "$first_without_venv" ]; then
    printf '%s\n' "$first_without_venv"
    return 0
  fi
  return 1
}

fail_missing_python() {
  cat >&2 <<'EOF'
familiekilder-mcp krever Python 3.11 eller nyere.
Installer Python 3.11+ og kjør kommandoen på nytt:
  macOS: https://www.python.org/downloads/macos/ (eller: brew install python)
  Linux: installer python3 og python3-venv fra pakkebehandleren
EOF
  exit 1
}

check_venv_support() {
  python_bin="$1"
  if ! has_venv_support "$python_bin"; then
    cat >&2 <<'EOF'
familiekilder-mcp-oppsett: Python mangler støtte for virtuelle miljøer (venv/ensurepip).
På Ubuntu og Debian: sudo apt install python3-venv
Kjør deretter kommandoen på nytt.
EOF
    exit 1
  fi
}

validate_existing_install() {
  python_bin="$1"
  target_dir="$2"
  "$python_bin" -I - "$target_dir" <<'PY'
from pathlib import Path
import stat
import sys
import tomllib

target = Path(sys.argv[1])

def require_real_dir(path: Path) -> None:
    meta = path.lstat()
    if stat.S_ISLNK(meta.st_mode) or not stat.S_ISDIR(meta.st_mode):
        raise SystemExit(1)

def require_real_file(path: Path) -> None:
    meta = path.lstat()
    if stat.S_ISLNK(meta.st_mode) or not stat.S_ISREG(meta.st_mode):
        raise SystemExit(1)

try:
    require_real_dir(target)
    require_real_dir(target / "scripts")
    require_real_file(target / "scripts" / "setup.py")
    pyproject = target / "pyproject.toml"
    require_real_file(pyproject)
    data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
except Exception:
    raise SystemExit(1) from None

if data.get("project", {}).get("name") != "familiekilder-mcp":
    raise SystemExit(1)
PY
}

confirm_existing_install() {
  if [ "${FAMILIEKILDER_REUSE_EXISTING:-}" = "1" ]; then
    return 0
  fi
  printf 'Mappen %s finnes allerede.\nStarte oppsettet derfra? Svar j bare hvis du installerte den selv. [j/N] ' "$1" >&2
  answer=""
  # The script itself may arrive on stdin (curl | sh), so the answer is read from the terminal.
  if ! { read -r answer </dev/tty; } 2>/dev/null; then
    printf '\n' >&2
    return 1
  fi
  case "$answer" in
    j | J | ja | Ja | JA) return 0 ;;
  esac
  return 1
}

extract_and_install() {
  python_bin="$1"
  archive_path="$2"
  root_dir="$3"
  target_dir="$4"
  "$python_bin" -I - "$archive_path" "$root_dir" "$target_dir" <<'PY'
from pathlib import Path, PurePosixPath
import ctypes
import errno
import os
import sys
import tarfile

archive_path = Path(sys.argv[1])
root_dir = Path(sys.argv[2]).resolve()
target_dir = Path(sys.argv[3])
root_dir.mkdir(parents=True, exist_ok=True)

top_levels = set()
entries = []
with tarfile.open(archive_path, "r:gz") as archive:
    for member in archive.getmembers():
        if member.type in (tarfile.XGLTYPE, tarfile.XHDTYPE):
            continue
        raw_name = member.name
        while raw_name.startswith("./"):
            raw_name = raw_name[2:]
        if not raw_name or raw_name == ".":
            continue
        posix_path = PurePosixPath(raw_name)
        if posix_path.is_absolute() or ".." in posix_path.parts or not posix_path.parts:
            raise SystemExit(f"Ugyldig sti i arkivet: {member.name}")
        if not (member.isdir() or member.isfile()):
            raise SystemExit(f"Ustøttet filtype i arkivet: {member.name}")
        top_levels.add(posix_path.parts[0])
        entries.append((member, posix_path.parts[1:]))

    if len(top_levels) != 1:
        raise SystemExit("Arkivet har ikke én samlet rotmappe.")

    for member, relative_parts in entries:
        if not relative_parts:
            continue
        target = (root_dir / Path(*relative_parts)).resolve()
        if not target.is_relative_to(root_dir):
            raise SystemExit(f"Sti utenfor målmappen: {member.name}")
        if member.isdir():
            target.mkdir(parents=True, exist_ok=True)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            source = archive.extractfile(member)
            if source is None:
                raise SystemExit(f"Kunne ikke lese fil fra arkivet: {member.name}")
            with source, target.open("wb") as handle:
                while True:
                    chunk = source.read(65536)
                    if not chunk:
                        break
                    handle.write(chunk)
            os.chmod(target, 0o755 if (member.mode & 0o111) else 0o644)

if not (root_dir / "scripts" / "setup.py").is_file():
    raise SystemExit("Arkivet mangler scripts/setup.py.")

def atomic_rename_noreplace(src: Path, dst: Path) -> None:
    src_b = os.fsencode(src)
    dst_b = os.fsencode(dst)
    if sys.platform == "darwin":
        libc = ctypes.CDLL(None, use_errno=True)
        renamex_np = getattr(libc, "renamex_np", None)
        if renamex_np is not None:
            renamex_np.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint]
            renamex_np.restype = ctypes.c_int
            # RENAME_EXCL = 0x00000004 on macOS
            if renamex_np(src_b, dst_b, 4) == 0:
                return
            err = ctypes.get_errno()
            if err not in (errno.ENOSYS, errno.ENOTSUP):
                raise OSError(err, os.strerror(err))
    elif sys.platform.startswith("linux"):
        libc = ctypes.CDLL(None, use_errno=True)
        renameat2 = getattr(libc, "renameat2", None)
        if renameat2 is not None:
            renameat2.argtypes = [
                ctypes.c_int,
                ctypes.c_char_p,
                ctypes.c_int,
                ctypes.c_char_p,
                ctypes.c_uint,
            ]
            renameat2.restype = ctypes.c_int
            # AT_FDCWD = -100, RENAME_NOREPLACE = 1 on Linux
            if renameat2(-100, src_b, -100, dst_b, 1) == 0:
                return
            err = ctypes.get_errno()
            if err not in (errno.ENOSYS, errno.EINVAL):
                raise OSError(err, os.strerror(err))
    # A check followed by os.rename could replace an empty folder created in between.
    raise SystemExit(
        "Filsystemet her støtter ikke sikker flytting av mappen. "
        "Kjør kommandoen fra en annen mappe, for eksempel hjemmemappen."
    )

try:
    atomic_rename_noreplace(root_dir, target_dir)
except FileExistsError:
    raise SystemExit("Målmappen familiekilder-mcp ble opprettet underveis. Prøv igjen.")
except OSError as exc:
    raise SystemExit(f"Kunne ikke flytte filene til {target_dir}: {exc.strerror or exc}")
PY
}

main() {
  base_dir="$(pwd)"
  target_dir="$base_dir/$TARGET_NAME"

  if [ -L "$target_dir" ]; then
    fail "$TARGET_NAME kan ikke være en symbolsk lenke."
  fi

  if [ -e "$target_dir" ]; then
    if [ ! -d "$target_dir" ]; then
      fail "$TARGET_NAME finnes allerede og er ikke en mappe. Kjør kommandoen fra en annen mappe."
    fi
    if [ -L "$target_dir/scripts" ] || [ -L "$target_dir/scripts/setup.py" ] || [ -L "$target_dir/pyproject.toml" ]; then
      fail "Mappen $TARGET_NAME inneholder symbolske lenker og kan ikke brukes."
    fi
    if [ ! -f "$target_dir/scripts/setup.py" ] || [ ! -f "$target_dir/pyproject.toml" ]; then
      fail "Mappen $TARGET_NAME finnes allerede, men ser ikke ut som en familiekilder-mcp-installasjon. Kjør kommandoen fra en annen mappe."
    fi
    # Validate with a Python from the system, never with one from the folder itself:
    # the folder may come from someone else, and its code runs only after a yes.
    python_bin="$(find_python)" || fail_missing_python
    if ! validate_existing_install "$python_bin" "$target_dir"; then
      fail "Mappen $TARGET_NAME finnes allerede, men ser ikke ut som en familiekilder-mcp-installasjon. Kjør kommandoen fra en annen mappe."
    fi
    if ! confirm_existing_install "$target_dir"; then
      fail "Bruker ikke den eksisterende mappen $TARGET_NAME. Svar j for å starte den, eller kjør kommandoen fra en annen mappe for en ny installasjon. Uten terminal: sett FAMILIEKILDER_REUSE_EXISTING=1."
    fi
    venv_python="$target_dir/.private/venv/bin/python"
    if [ ! -L "$target_dir/.private" ] && [ ! -L "$target_dir/.private/venv" ] && [ ! -L "$target_dir/.private/venv/bin" ] && [ -x "$venv_python" ]; then
      if "$venv_python" -I -c 'import familiekilder.source_cli' >/dev/null 2>&1; then
        printf 'Starter eksisterende oppsett i %s …\n' "$target_dir"
        exec "$venv_python" -I -m familiekilder setup "$@"
      fi
    fi
    check_venv_support "$python_bin"
    printf 'Fullfører oppsett i %s …\n' "$target_dir"
    exec "$python_bin" -I "$target_dir/scripts/setup.py" "$@"
  fi

  python_bin="$(find_python)" || fail_missing_python
  check_venv_support "$python_bin"

  if ! command -v curl >/dev/null 2>&1; then
    fail "curl ble ikke funnet. Installer manuelt fra https://github.com/familiekilder/familiekilder-mcp."
  fi

  trap cleanup EXIT INT TERM
  STAGE_DIR="$(mktemp -d "$base_dir/.familiekilder-install.XXXXXX")" || fail "Kunne ikke opprette midlertidig mappe i $base_dir."

  printf 'Laster ned familiekilder-mcp til %s …\n' "$target_dir"
  archive_file="$STAGE_DIR/source.tar.gz"
  if [ -n "${FAMILIEKILDER_ARCHIVE_URL:-}" ]; then
    curl -fsSL "$FAMILIEKILDER_ARCHIVE_URL" -o "$archive_file" || fail "Kunne ikke laste ned kildekoden."
  else
    curl -fsSL --proto '=https' --tlsv1.2 "$DEFAULT_ARCHIVE_URL" -o "$archive_file" || fail "Kunne ikke laste ned kildekoden fra GitHub."
  fi

  extracted_dir="$STAGE_DIR/root"
  extract_and_install "$python_bin" "$archive_file" "$extracted_dir" "$target_dir" || fail "Kunne ikke pakke ut eller plassere kildekoden."

  cleanup
  STAGE_DIR=""
  trap - EXIT INT TERM

  exec "$python_bin" -I "$target_dir/scripts/setup.py" "$@"
}

main "$@"
