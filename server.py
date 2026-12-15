"""
Serveur MCP pour le Moodle de l'Université Côte d'Azur (lms.univ-cotedazur.fr).

Utilise l'API REST des web services Moodle avec un jeton personnel
(service "moodle_mobile_app"). Voir README.md pour obtenir le jeton.

Variables d'environnement :
  MOODLE_URL           URL du Moodle (défaut : https://lms.univ-cotedazur.fr/2026)
  MOODLE_TOKEN         jeton web service (obligatoire)
  MOODLE_DOWNLOAD_DIR  dossier de téléchargement (défaut : ~/Moodle)
  MOODLE_TZ            fuseau horaire d'affichage (défaut : Europe/Paris)

Lancement :
  python server.py                 # stdio (Claude Desktop, Claude Code)
  python server.py --http --port 8000   # HTTP streamable (connecteur distant)
"""

from __future__ import annotations

import argparse
import asyncio
import html
import os
import re
import time
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse
from zoneinfo import ZoneInfo

import httpx
from mcp.server.fastmcp import FastMCP


def _load_dotenv(path: Path = Path(__file__).with_name(".env")) -> None:
    """Charge un .env simple (CLE=valeur) à côté de server.py, sans écraser l'environnement."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, val = line.partition("=")
        os.environ.setdefault(key.strip(), val.strip().strip('"').strip("'"))


_load_dotenv()

MOODLE_URL = os.environ.get("MOODLE_URL", "https://lms.univ-cotedazur.fr/2026").rstrip("/")
MOODLE_TOKEN = os.environ.get("MOODLE_TOKEN", "").strip()
DOWNLOAD_DIR = Path(os.environ.get("MOODLE_DOWNLOAD_DIR", str(Path.home() / "Moodle"))).expanduser()
TZ = ZoneInfo(os.environ.get("MOODLE_TZ", "Europe/Paris"))
MAX_TEXT_CHARS = 60_000

mcp = FastMCP(
    "moodle-unice",
    instructions=(
        "Accès au Moodle de l'Université Côte d'Azur de l'étudiant : cours, contenus, "
        "devoirs et échéances, notes, forums et fichiers. Les identifiants de cours "
        "viennent de list_courses ; les identifiants de forum et de devoir (instance) "
        "viennent de get_course_contents ou get_assignments."
    ),
)


# --------------------------------------------------------------------------- #
# Client Moodle
# --------------------------------------------------------------------------- #

class MoodleError(Exception):
    pass


def _flatten(value: Any, prefix: str = "") -> dict[str, Any]:
    """Encode des paramètres imbriqués au format attendu par Moodle :
    {"courseids": [3, 5]} -> {"courseids[0]": 3, "courseids[1]": 5}."""
    out: dict[str, Any] = {}
    if isinstance(value, dict):
        for k, v in value.items():
            out.update(_flatten(v, f"{prefix}[{k}]" if prefix else str(k)))
    elif isinstance(value, (list, tuple)):
        for i, v in enumerate(value):
            out.update(_flatten(v, f"{prefix}[{i}]"))
    elif isinstance(value, bool):
        out[prefix] = int(value)
    elif value is not None:
        out[prefix] = value
    return out


_HERE = Path(__file__).resolve().parent
_PY = r".venv\Scripts\python" if os.name == "nt" else ".venv/bin/python"
TOKEN_HELP = (
    f"Pour obtenir un nouveau jeton (environ 1 minute), dans {_HERE} : "
    f"lancez `{_PY} configure.py url`, ouvrez l'adresse dans le navigateur où vous êtes connecté au LMS "
    "(outils de développement, onglet Réseau, en-tête location de launch.php), puis "
    f"`{_PY} configure.py token \"moodlemobile://token=…\"` et `{_PY} configure.py check`. "
    "Aucune config Claude n'est à modifier. Détails : README.md, section « Renouveler le jeton »."
)
INVALID_TOKEN_MSG = (
    "Jeton Moodle invalide : il a expiré ou a été révoqué (ou MOODLE_URL pointe vers une autre année du LMS). "
    + TOKEN_HELP
)
MISSING_TOKEN_MSG = f"MOODLE_TOKEN n'est pas défini (fichier {_HERE / '.env'} absent ou vide). " + TOKEN_HELP


async def call(function: str, **params: Any) -> Any:
    if not MOODLE_TOKEN:
        raise MoodleError(MISSING_TOKEN_MSG)
    data = {
        "wstoken": MOODLE_TOKEN,
        "wsfunction": function,
        "moodlewsrestformat": "json",
        **_flatten(params),
    }
    async with httpx.AsyncClient(timeout=30, follow_redirects=True) as client:
        r = await client.post(f"{MOODLE_URL}/webservice/rest/server.php", data=data)
    r.raise_for_status()
    res = r.json()
    if isinstance(res, dict) and "exception" in res:
        if res.get("errorcode") == "invalidtoken":
            raise MoodleError(INVALID_TOKEN_MSG)
        raise MoodleError(f"{function} -> {res.get('errorcode')}: {res.get('message')}")
    return res


_userid: int | None = None


async def userid() -> int:
    global _userid
    if _userid is None:
        info = await call("core_webservice_get_site_info")
        _userid = int(info["userid"])
    return _userid


def strip_html(text: str | None, limit: int | None = None) -> str:
    if not text:
        return ""
    text = re.sub(r"<(br|/p|/div|/li|/h\d)[^>]*>", "\n", text, flags=re.I)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text).strip()
    if limit and len(text) > limit:
        text = text[:limit] + "…"
    return text


def fmt_ts(ts: int | None) -> str | None:
    if not ts:
        return None
    return datetime.fromtimestamp(int(ts), TZ).strftime("%Y-%m-%d %H:%M")


# --------------------------------------------------------------------------- #
# Outils
# --------------------------------------------------------------------------- #

@mcp.tool()
async def get_site_info() -> dict:
    """Vérifie la connexion : nom du site, utilisateur connecté et version de Moodle."""
    info = await call("core_webservice_get_site_info")
    return {
        "site": info.get("sitename"),
        "url": info.get("siteurl"),
        "user": info.get("fullname"),
        "userid": info.get("userid"),
        "moodle_release": info.get("release"),
    }


@mcp.tool()
async def list_courses(include_hidden: bool = False) -> list[dict]:
    """Liste les cours auxquels l'étudiant est inscrit (id, nom, progression, dernier accès)."""
    courses = await call("core_enrol_get_users_courses", userid=await userid())
    out = []
    for c in courses:
        if c.get("hidden") and not include_hidden:
            continue
        out.append({
            "id": c["id"],
            "name": c.get("fullname"),
            "shortname": c.get("shortname"),
            "progress_percent": c.get("progress"),
            "last_access": fmt_ts(c.get("lastaccess")),
            "url": f"{MOODLE_URL}/course/view.php?id={c['id']}",
        })
    out.sort(key=lambda x: x["last_access"] or "", reverse=True)
    return out


@mcp.tool()
async def get_course_contents(course_id: int, include_descriptions: bool = False) -> list[dict]:
    """Contenu d'un cours, section par section : activités (devoirs, forums, quiz, pages…)
    et fichiers avec leur URL. `instance` est l'identifiant à utiliser pour les forums et devoirs."""
    sections = await call("core_course_get_contents", courseid=course_id)
    out = []
    for s in sections:
        modules = []
        for m in s.get("modules", []):
            if not m.get("uservisible", True):
                continue
            mod = {
                "cmid": m.get("id"),
                "instance": m.get("instance"),
                "type": m.get("modname"),
                "name": html.unescape(m.get("name") or ""),
                "url": m.get("url"),
            }
            if include_descriptions and m.get("description"):
                mod["description"] = strip_html(m["description"], 1500)
            files = [
                {
                    "filename": f.get("filename"),
                    "fileurl": f.get("fileurl"),
                    "size": f.get("filesize"),
                    "mimetype": f.get("mimetype"),
                    "modified": fmt_ts(f.get("timemodified")),
                }
                for f in m.get("contents", []) or []
                if f.get("type") == "file"
            ]
            if files:
                mod["files"] = files
            modules.append(mod)
        section = {"section": html.unescape(s.get("name") or ""), "modules": modules}
        if include_descriptions and s.get("summary"):
            section["summary"] = strip_html(s["summary"], 1500)
        if modules or section.get("summary"):
            out.append(section)
    return out


@mcp.tool()
async def get_upcoming_deadlines(days: int = 30, limit: int = 50) -> list[dict]:
    """Échéances à venir (devoirs, quiz, etc.) sur les `days` prochains jours, tous cours confondus."""
    now = int(time.time())
    res = await call(
        "core_calendar_get_action_events_by_timesort",
        timesortfrom=now,
        timesortto=now + days * 86400,
        limitnum=limit,
    )
    return [
        {
            "name": e.get("name"),
            "course": (e.get("course") or {}).get("fullname"),
            "type": e.get("modulename"),
            "due": fmt_ts(e.get("timesort")),
            "action": (e.get("action") or {}).get("name"),
            "url": e.get("url"),
        }
        for e in res.get("events", [])
    ]


@mcp.tool()
async def get_assignments(course_id: int | None = None) -> list[dict]:
    """Devoirs d'un cours (ou de tous les cours si course_id est omis) avec dates et consignes."""
    params = {"courseids": [course_id]} if course_id else {}
    res = await call("mod_assign_get_assignments", **params)
    out = []
    for c in res.get("courses", []):
        for a in c.get("assignments", []):
            out.append({
                "assign_id": a["id"],
                "cmid": a.get("cmid"),
                "course": c.get("fullname"),
                "name": a.get("name"),
                "opens": fmt_ts(a.get("allowsubmissionsfromdate")),
                "due": fmt_ts(a.get("duedate")),
                "cutoff": fmt_ts(a.get("cutoffdate")),
                "instructions": strip_html(a.get("intro"), 3000),
                "attachments": [
                    {"filename": f.get("filename"), "fileurl": f.get("fileurl")}
                    for f in a.get("introattachments", []) or []
                ],
                "url": f"{MOODLE_URL}/mod/assign/view.php?id={a.get('cmid')}",
            })
    out.sort(key=lambda x: x["due"] or "9999")
    return out


@mcp.tool()
async def get_submission_status(assign_id: int) -> dict:
    """État de remise d'un devoir (assign_id vient de get_assignments) : statut, notation, note et commentaire."""
    res = await call("mod_assign_get_submission_status", assignid=assign_id)
    last = res.get("lastattempt") or {}
    sub = last.get("submission") or {}
    fb = res.get("feedback") or {}
    feedback_text = []
    for p in fb.get("plugins", []) or []:
        for t in p.get("editorfields", []) or []:
            if t.get("text"):
                feedback_text.append(strip_html(t["text"], 3000))
    return {
        "submission_status": sub.get("status"),
        "submitted_at": fmt_ts(sub.get("timemodified")),
        "grading_status": last.get("gradingstatus"),
        "locked": last.get("locked"),
        "grade": fb.get("gradefordisplay") and strip_html(fb["gradefordisplay"]),
        "graded_at": fmt_ts(fb.get("gradeddate")),
        "feedback": "\n\n".join(feedback_text) or None,
    }


@mcp.tool()
async def get_grades(course_id: int) -> list[dict]:
    """Notes de l'étudiant dans un cours. Utilise le carnet de notes ; si le site le cache aux
    étudiants (cas de l'UniCA), reconstitue les notes à partir des devoirs du cours."""
    try:
        res = await call("gradereport_user_get_grade_items", courseid=course_id, userid=await userid())
    except MoodleError as e:
        if "nopermissiontoviewgrades" not in str(e):
            raise
        return await _grades_from_assignments(course_id)
    users = res.get("usergrades", [])
    if not users:
        return []
    out = []
    for g in users[0].get("gradeitems", []):
        out.append({
            "item": g.get("itemname") or ("Total du cours" if g.get("itemtype") == "course" else g.get("itemtype")),
            "type": g.get("itemmodule") or g.get("itemtype"),
            "grade": g.get("gradeformatted"),
            "range": g.get("rangeformatted"),
            "percentage": g.get("percentageformatted"),
            "feedback": strip_html(g.get("feedback"), 1500) or None,
            "graded_at": fmt_ts(g.get("gradedategraded")),
        })
    return out


async def _grades_from_assignments(course_id: int) -> list[dict]:
    assigns = await get_assignments(course_id)

    async def one(a: dict) -> dict:
        try:
            st = await get_submission_status(a["assign_id"])
        except MoodleError as e:
            st = {"error": str(e)}
        return {
            "item": a["name"],
            "type": "assign",
            "grade": st.get("grade"),
            "grading_status": st.get("grading_status"),
            "submission_status": st.get("submission_status"),
            "feedback": st.get("feedback"),
            "graded_at": st.get("graded_at"),
            "source": "devoir (carnet de notes non accessible aux étudiants)",
        }

    return list(await asyncio.gather(*(one(a) for a in assigns)))


@mcp.tool()
async def get_forum_discussions(forum_id: int, page: int = 0, per_page: int = 20) -> list[dict]:
    """Discussions d'un forum (forum_id = `instance` d'un module de type forum, ex. Annonces)."""
    res = await call("mod_forum_get_forum_discussions", forumid=forum_id, page=page, perpage=per_page)
    return [
        {
            "discussion_id": d.get("discussion"),
            "subject": d.get("name") or d.get("subject"),
            "author": d.get("userfullname"),
            "created": fmt_ts(d.get("created")),
            "last_post": fmt_ts(d.get("timemodified")),
            "replies": d.get("numreplies"),
            "message": strip_html(d.get("message"), 2000),
        }
        for d in res.get("discussions", [])
    ]


@mcp.tool()
async def get_discussion_posts(discussion_id: int) -> list[dict]:
    """Tous les messages d'une discussion de forum."""
    res = await call("mod_forum_get_discussion_posts", discussionid=discussion_id, sortdirection="ASC")
    return [
        {
            "author": (p.get("author") or {}).get("fullname"),
            "subject": p.get("subject"),
            "created": fmt_ts(p.get("timecreated")),
            "message": strip_html(p.get("message"), 5000),
            "attachments": [
                {"filename": a.get("filename"), "fileurl": a.get("fileurl")}
                for a in p.get("attachments", []) or []
            ],
        }
        for p in res.get("posts", [])
    ]


@mcp.tool()
async def search_files(query: str, course_id: int | None = None) -> list[dict]:
    """Cherche un fichier par nom (insensible à la casse) dans un cours ou dans tous les cours."""
    q = query.lower()
    if course_id:
        course_ids = [(course_id, None)]
    else:
        course_ids = [(c["id"], c["name"]) for c in await list_courses()]
    hits = []
    for cid, cname in course_ids:
        try:
            sections = await get_course_contents(cid)
        except MoodleError:
            continue
        for s in sections:
            for m in s["modules"]:
                for f in m.get("files", []):
                    if q in (f["filename"] or "").lower() or q in (m["name"] or "").lower():
                        hits.append({
                            "course_id": cid,
                            "course": cname,
                            "section": s["section"],
                            "activity": m["name"],
                            **f,
                        })
    return hits


def _ws_file_url(fileurl: str) -> str:
    if not fileurl.startswith(MOODLE_URL) and urlparse(fileurl).netloc != urlparse(MOODLE_URL).netloc:
        raise MoodleError("Seuls les fichiers du Moodle configuré peuvent être téléchargés.")
    if "/webservice/pluginfile.php" not in fileurl:
        fileurl = fileurl.replace("/pluginfile.php", "/webservice/pluginfile.php", 1)
    return fileurl


def _extract_text(path: Path) -> str | None:
    suffix = path.suffix.lower()
    if suffix in {".txt", ".md", ".csv", ".py", ".json", ".tex", ".html", ".ipynb", ".r", ".sql"}:
        return path.read_text(errors="replace")[:MAX_TEXT_CHARS]
    if suffix == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError:
            return None
        reader = PdfReader(str(path))
        parts = []
        total = 0
        for i, page in enumerate(reader.pages, 1):
            t = page.extract_text() or ""
            parts.append(f"--- page {i} ---\n{t}")
            total += len(t)
            if total > MAX_TEXT_CHARS:
                break
        return "\n".join(parts)[:MAX_TEXT_CHARS]
    return None


@mcp.tool()
async def download_file(fileurl: str, subfolder: str | None = None, return_text: bool = True) -> dict:
    """Télécharge un fichier Moodle (fileurl vient de get_course_contents, get_assignments ou
    search_files) dans MOODLE_DOWNLOAD_DIR. Si return_text est vrai, renvoie aussi le texte
    (PDF, txt, md, code…) pour pouvoir le lire directement."""
    if not MOODLE_TOKEN:
        raise MoodleError(MISSING_TOKEN_MSG)
    url = _ws_file_url(fileurl)
    filename = unquote(Path(urlparse(url).path).name) or "fichier"
    safe_sub = re.sub(r"[^\w\- .]", "_", subfolder).strip() if subfolder else ""
    dest_dir = DOWNLOAD_DIR / safe_sub if safe_sub else DOWNLOAD_DIR
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / re.sub(r"[/\\]", "_", filename)

    async with httpx.AsyncClient(timeout=120, follow_redirects=True) as client:
        async with client.stream("GET", url, params={"token": MOODLE_TOKEN}) as r:
            r.raise_for_status()
            ctype = r.headers.get("content-type", "")
            with open(dest, "wb") as fh:
                async for chunk in r.aiter_bytes():
                    fh.write(chunk)

    if "application/json" in ctype:
        msg = dest.read_text(errors="replace")[:500]
        dest.unlink(missing_ok=True)
        if '"invalidtoken"' in msg:
            raise MoodleError(INVALID_TOKEN_MSG)
        raise MoodleError(f"Téléchargement refusé par Moodle : {msg}")

    result: dict[str, Any] = {"path": str(dest), "bytes": dest.stat().st_size}
    if return_text:
        text = _extract_text(dest)
        if text is not None:
            result["text"] = text
            result["truncated"] = len(text) >= MAX_TEXT_CHARS
    return result


# --------------------------------------------------------------------------- #

def main() -> None:
    parser = argparse.ArgumentParser(description="Serveur MCP Moodle UniCA")
    parser.add_argument("--http", action="store_true", help="HTTP streamable au lieu de stdio")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()

    if args.http:
        mcp.settings.host = args.host
        mcp.settings.port = args.port
        mcp.run(transport="streamable-http")
    else:
        mcp.run()


if __name__ == "__main__":
    main()
