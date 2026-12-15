"""
Helper commands for setting up moodle-mcp (meant to be run by a person or an AI agent).

  python configure.py site https://lms.univ-cotedazur.fr/2027   set MOODLE_URL in .env (new academic year)
  python configure.py url                       print the launch.php URL the user must open in their browser
  python configure.py token "moodlemobile://token=..."   decode the link (or take a raw 32-char token)
                                                and save MOODLE_TOKEN to .env (never printed)
  python configure.py check                     call core_webservice_get_site_info with the saved token
  python configure.py desktop [--dry-run] [--replace]   add the server to Claude Desktop's config (backup made
                                                first; --replace overwrites an entry pointing elsewhere)
  python configure.py claude-code               print the `claude mcp add` command for Claude Code

Run it with the virtualenv's Python (.venv/Scripts/python.exe on Windows, .venv/bin/python elsewhere),
except `url` and `token`, which only need the standard library.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ENV_FILE = ROOT / ".env"
SERVER = ROOT / "server.py"
SERVER_NAME = "moodle-unice"


def venv_python() -> Path:
    win = ROOT / ".venv" / "Scripts" / "python.exe"
    return win if os.name == "nt" else ROOT / ".venv" / "bin" / "python"


# --------------------------------------------------------------------------- #
# .env
# --------------------------------------------------------------------------- #

def read_env() -> dict[str, str]:
    out: dict[str, str] = {}
    if ENV_FILE.is_file():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, _, v = line.partition("=")
                out[k.strip()] = v.strip()
    return out


def write_env(values: dict[str, str]) -> None:
    env = read_env()
    env.update(values)
    ENV_FILE.write_text("".join(f"{k}={v}\n" for k, v in env.items()), encoding="utf-8", newline="\n")
    try:
        os.chmod(ENV_FILE, 0o600)
    except OSError:
        pass


# --------------------------------------------------------------------------- #
# Commands
# --------------------------------------------------------------------------- #

def cmd_site(url: str) -> None:
    url = url.strip().rstrip("/")
    if not url.startswith("https://"):
        sys.exit("The Moodle URL must start with https://")
    write_env({"MOODLE_URL": url})
    print(f"MOODLE_URL={url} saved to {ENV_FILE}. The old token will not work on another site: get a new one "
          "(python configure.py url, then token, then check).")


def cmd_url() -> None:
    from get_token import launch_url
    print(launch_url())


def cmd_token(link: str) -> None:
    from get_token import decode
    raw = link.strip().strip('"').strip("'")
    is_plain = len(raw) == 32 and all(c in "0123456789abcdefABCDEF" for c in raw)
    try:
        token = raw if is_plain else decode(raw)
    except Exception as e:  # noqa: BLE001
        sys.exit(f"Could not decode the link ({type(e).__name__}). Copy the full 'moodlemobile://token=...' value again.")
    if len(token) != 32 or not token.isalnum():
        sys.exit("The decoded token does not look like a Moodle token (32 hex chars). Check the copied link.")
    write_env({"MOODLE_TOKEN": token})
    print(f"Token saved to {ENV_FILE} (not printed). Next: python configure.py check")


def cmd_check() -> None:
    import asyncio
    import logging
    logging.disable(logging.INFO)
    sys.path.insert(0, str(ROOT))
    import server  # loads .env itself
    try:
        info = asyncio.run(server.get_site_info())
    except Exception as e:  # noqa: BLE001
        sys.exit(f"FAILED: {type(e).__name__}: {e}")
    print(json.dumps(info, ensure_ascii=False, indent=2))
    print("OK: the token works.")


def desktop_config_candidates() -> list[Path]:
    """Where Claude Desktop may keep claude_desktop_config.json, most specific first."""
    home = Path.home()
    if sys.platform == "darwin":
        return [home / "Library" / "Application Support" / "Claude" / "claude_desktop_config.json"]
    if os.name != "nt":
        return [home / ".config" / "Claude" / "claude_desktop_config.json"]
    local = Path(os.environ.get("LOCALAPPDATA", home / "AppData" / "Local"))
    roaming = Path(os.environ.get("APPDATA", home / "AppData" / "Roaming"))
    found: list[Path] = []
    # Microsoft Store build, newer layout: %LOCALAPPDATA%\Claude-Data\claude_<id>\
    found += sorted(local.glob("Claude-Data/claude_*/claude_desktop_config.json"))
    # Microsoft Store build, packaged layout (unless the data was moved out: .user-data-left marker)
    for pkg in sorted(local.glob("Packages/Claude_*/LocalCache/Roaming/Claude")):
        if not any(pkg.glob(".user-data-left*")):
            found.append(pkg / "claude_desktop_config.json")
    # Classic installer
    found.append(roaming / "Claude" / "claude_desktop_config.json")
    return found


def pick_desktop_config() -> Path:
    cands = desktop_config_candidates()
    for c in cands:
        if c.is_file():
            return c
    for c in cands:
        if c.parent.is_dir():
            return c
    return cands[-1]


def cmd_desktop(dry_run: bool, replace: bool) -> None:
    py = venv_python()
    if not py.is_file():
        sys.exit(f"Virtualenv not found at {py}. Create it first (see AGENTS.md step 1).")
    cfg = pick_desktop_config()
    print("Candidates checked:")
    for c in desktop_config_candidates():
        print(f"  {'[exists] ' if c.is_file() else '         '}{c}")
    print(f"Using: {cfg}")
    data = json.loads(cfg.read_text(encoding="utf-8")) if cfg.is_file() else {}
    entry = {"command": str(py), "args": [str(SERVER)]}
    servers = data.setdefault("mcpServers", {})
    if servers.get(SERVER_NAME) == entry:
        print(f"'{SERVER_NAME}' is already configured. Nothing to do.")
        return
    old = servers.get(SERVER_NAME)
    if old is not None:
        print(f"'{SERVER_NAME}' already exists and points elsewhere: {json.dumps(old)}")
        if not replace:
            sys.exit("Not changed. Ask the user whether to replace it, then rerun with --replace.")
        print("Replacing it (--replace).")
    servers[SERVER_NAME] = entry
    if dry_run:
        print("Dry run, would write mcpServers:", json.dumps(servers, indent=2))
        return
    cfg.parent.mkdir(parents=True, exist_ok=True)
    if cfg.is_file():
        backup = cfg.with_name(cfg.name + f".bak-{time.strftime('%Y%m%d-%H%M%S')}")
        shutil.copy2(cfg, backup)
        print(f"Backup: {backup}")
    cfg.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Added '{SERVER_NAME}'. The user must fully quit and reopen Claude Desktop.")


def cmd_claude_code() -> None:
    print(f'claude mcp add --scope user {SERVER_NAME} -- "{venv_python()}" "{SERVER}"')


def main(argv: list[str]) -> None:
    if not argv or argv[0] in {"-h", "--help"}:
        print(__doc__)
        return
    # Let .env provide MOODLE_URL (and the rest) to get_token / server, without overriding the environment.
    for k, v in read_env().items():
        os.environ.setdefault(k, v)
    cmd, rest = argv[0], argv[1:]
    if cmd == "site":
        if not rest:
            sys.exit("Usage: python configure.py site https://lms.univ-cotedazur.fr/<year>")
        cmd_site(rest[0])
    elif cmd == "url":
        cmd_url()
    elif cmd == "token":
        if not rest:
            sys.exit('Usage: python configure.py token "moodlemobile://token=..."')
        cmd_token(rest[0])
    elif cmd == "check":
        cmd_check()
    elif cmd == "desktop":
        cmd_desktop("--dry-run" in rest, "--replace" in rest)
    elif cmd == "claude-code":
        cmd_claude_code()
    else:
        sys.exit(f"Unknown command {cmd!r}. Run: python configure.py --help")


if __name__ == "__main__":
    main(sys.argv[1:])
