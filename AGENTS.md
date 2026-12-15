# Setup runbook for AI agents

You are an AI coding agent (Claude Code, Codex, Cursor…) asked to install this MCP server for a student
of Université Côte d'Azur. Follow these steps in order. Each step says **who** does it:

- **AGENT**: you do it yourself with your shell/file tools.
- **USER**: only the user can do it (browser login, restarting an app). Tell them exactly what to do,
  using the message given, translated into the user's language, then wait for their answer.

Talk to the user in their language. Keep them informed of what you are doing in one line per step.

## Hard rules

- **Never ask for, type, or handle the user's university password.** Login happens only in their own browser.
- The Moodle token gives full access to the user's Moodle account (like the mobile app). Store it **only** in
  `.env` (git-ignored) via `configure.py token`. Never print it, commit it, put it in a URL, or paste it in
  a config file. If the user pastes it in the chat, that's fine to use, but remind them they can revoke it
  (Moodle > Profile > Security keys, `/user/managetoken.php`).
- Before modifying a Claude Desktop or Claude Code config, say so. `configure.py desktop` makes a backup.
- All server tools are read-only; do not add tools that submit or post anything unless the user asks.

## Step 0: get the code (AGENT)

Skip this step if you are already inside a clone of this repository (`server.py` and this file are in the
current directory).

Otherwise clone it into a **permanent** folder, because the Claude configs will point to it.
Default: `moodle-mcp` in the user's home folder (`~/moodle-mcp`, i.e. `C:\Users\<name>\moodle-mcp` on Windows).
If that folder already exists and is a clone of this repo, `git pull` instead; if it exists and is something
else, ask the user where to put it.

```bash
git clone https://github.com/MatveiMKS/moodle-mcp.git ~/moodle-mcp
cd ~/moodle-mcp
```

In Windows PowerShell, `~` is not expanded for `git`: use `"$HOME\moodle-mcp"` instead.

No `git`? Download and extract https://github.com/MatveiMKS/moodle-mcp/archive/refs/heads/main.zip instead
(the folder inside is `moodle-mcp-main`; rename it to `moodle-mcp`).

All following commands run from that folder.

## Step 1: install (AGENT)

Requires Python ≥ 3.10 (`python --version`, or `python3`/`py` depending on the system). If no suitable
Python is installed, tell the user (USER step): install it from https://www.python.org/downloads/
(on Windows, tick "Add python.exe to PATH"), then tell you when it's done.

From the repository root:

```bash
python -m venv .venv
# Windows
.venv\Scripts\python -m pip install -r requirements.txt
# macOS / Linux
.venv/bin/python -m pip install -r requirements.txt
```

Below, `PY` means `.venv\Scripts\python` (Windows) or `.venv/bin/python` (macOS/Linux).

Sanity check: `PY -c "import server"` must succeed. (On Windows, `tzdata` is required for time zones;
it's in requirements.txt.)

If `.env` already contains `MOODLE_TOKEN`, run `PY configure.py check`. If it prints `OK`, skip to step 4.

## Step 2: get the Moodle token (USER, with your help)

The university uses SSO (CAS), so there is no password-based token endpoint. The token is obtained by
"launching the mobile app" from a logged-in browser: Moodle redirects to `moodlemobile://token=…`, which the
browser cannot open, and the user copies that link.

AGENT: run `PY configure.py url` and give the printed URL to the user with this message:

> 1. In Chrome or Edge, log in to https://lms.univ-cotedazur.fr/2026 as usual.
> 2. Open a **new tab**, press **F12** (developer tools) and go to the **Network** tab. Check **Preserve log**.
> 3. In that same tab, open this address: `<URL printed by configure.py url>`
> 4. In the Network list, click the request named **launch.php**. Under **Headers → Response Headers**,
>    copy the value of **location**. It starts with `moodlemobile://token=`.
>    (Sometimes it also shows as a red error in the **Console** tab: "Failed to launch 'moodlemobile://token=…'".)
> 5. Send me that link (or run `python configure.py token "<link>"` yourself if you prefer not to share it).

Notes for you:
- If the page just shows a normal Moodle page and no `launch.php` redirect appears, the user is probably not
  logged in in that browser, or "Preserve log" was not checked before loading. Ask them to retry.
- `ERR_BLOCKED_BY_CLIENT` lines in the console come from ad blockers (analytics). Ignore them.
- Alternative: the "Security keys" page (`/user/managetoken.php`) may list a "Moodle mobile web service" key.
  The user can copy it, then save it with `PY configure.py token "<32-char key>"`.

## Step 3: save and verify the token (AGENT)

```bash
PY configure.py token "moodlemobile://token=…"
PY configure.py check
```

`check` must print the site name, the user's name and `OK`. Errors:
- `invalidtoken`: wrong or revoked token; redo step 2.
- `MOODLE_TOKEN n'est pas défini`: `.env` is missing or empty.

## Step 4: register the server in the user's Claude apps (AGENT)

Ask which apps they use (Claude Code, Claude Desktop, or both) if you don't know.

**Claude Code**: `PY configure.py claude-code` prints the command. Run it. If `claude` is not on PATH, look
for it in `~/.local/bin/claude` (`claude.exe` on Windows). If it says `moodle-unice` already exists, check it with
`claude mcp get moodle-unice`; if it points to another folder, ask the user, then `claude mcp remove moodle-unice -s user`
and add it again. Then `claude mcp get moodle-unice` should show
`Connected`. The tools appear in **new** Claude Code sessions.

**Claude Desktop**: `PY configure.py desktop --dry-run` to see which config file will be used, then
`PY configure.py desktop`. If it reports that `moodle-unice` already exists and points elsewhere (an older
install), ask the user before rerunning with `--replace`. Config locations it handles:
- Windows, Microsoft Store build: `%LOCALAPPDATA%\Claude-Data\claude_<id>\claude_desktop_config.json`
  (newer), or `%LOCALAPPDATA%\Packages\Claude_<id>\LocalCache\Roaming\Claude\` (older)
- Windows, classic installer: `%APPDATA%\Claude\claude_desktop_config.json`
- macOS: `~/Library/Application Support/Claude/claude_desktop_config.json`
- Linux: `~/.config/Claude/claude_desktop_config.json`

If you run inside a sandboxed app and the file you edit is not the one Claude Desktop reads (the server does
not show up after restart), run the same command from the user's own terminal instead.

The token is **not** written into these configs: `server.py` reads `.env` next to itself.

## Step 5: finish (USER)

Tell the user:

> Setup is done. **Fully quit** Claude Desktop (tray icon → Quit, not just closing the window) and reopen it;
> for Claude Code, start a new session. Then ask something like "What are my upcoming Moodle deadlines?".

If you can, verify yourself in a new session by calling the `get_site_info` tool.

## Reference

- Tools, behaviour and known LMS quirks: see `CLAUDE.md` and `README.md`.
- `server.py --http` exists but has **no authentication**: never expose it publicly.
