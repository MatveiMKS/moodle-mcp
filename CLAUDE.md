# Contexte projet : moodle-mcp

**Installation / configuration pour un utilisateur : suivre [AGENTS.md](AGENTS.md).** Ce fichier-ci décrit le code.

## Objectif
Serveur MCP (Python) qui connecte Claude au Moodle de l'Université Côte d'Azur :
`https://lms.univ-cotedazur.fr/2026`. L'usage visé est Claude Code et Claude Desktop en local (stdio).

## Fichiers
- `server.py` : FastMCP (SDK `mcp` **épinglé <2**, car la v2 a renommé FastMCP en MCPServer). 11 outils en lecture seule :
  get_site_info, list_courses, get_course_contents, get_upcoming_deadlines, get_assignments,
  get_submission_status, get_grades, get_forum_discussions, get_discussion_posts, search_files, download_file.
- `get_token.py` : URL de lancement de l'appli mobile (`admin/tool/mobile/launch.php?service=moodle_mobile_app&passport=…&urlscheme=moodlemobile`)
  et décodage de `moodlemobile://token=<base64>` (format `signature:::token[:::privatetoken]`).
- `configure.py` : commandes d'installation (`site`, `url`, `token`, `check`, `desktop`, `claude-code`), utilisées par AGENTS.md.
  Il charge `.env` dans l'environnement (sans l'écraser), donc `MOODLE_URL` peut y être changé pour une nouvelle année.
- Jeton invalide (`invalidtoken`, aussi renvoyé en JSON par pluginfile.php) : `server.py` remplace l'erreur brute par
  `INVALID_TOKEN_MSG`, qui explique comment renouveler le jeton.

## Fonctionnement
- Les appels passent par `POST {MOODLE_URL}/webservice/rest/server.php` (wstoken, wsfunction, moodlewsrestformat=json).
  Les paramètres imbriqués sont aplatis par `_flatten` (`courseids[0]=…`). Une erreur Moodle (`{"exception":…}`) lève `MoodleError`.
- Les fichiers passent par `/webservice/pluginfile.php?token=…`. `download_file` enregistre dans MOODLE_DOWNLOAD_DIR et renvoie le texte (PDF via pypdf, tronqué à 60k caractères).
- `server.py` charge `.env` (à côté de lui) sans écraser l'environnement : le jeton n'apparaît dans aucune config MCP.
- Sous Windows, `tzdata` est nécessaire (sinon `ZoneInfo("Europe/Paris")` plante à l'import).
- Mode `--http` (streamable-http, /mcp) : il fonctionne mais n'a pas d'authentification. Ne pas l'exposer publiquement.

## Comportement observé sur le vrai LMS (Moodle 5.1.9+, décembre 2026)
- `get_grades` : le carnet de notes est caché aux étudiants (`nopermissiontoviewgrades` sur tous les cours,
  `gradereport_overview_get_course_grades` vide). Repli automatique : notes lues via mod_assign_get_submission_status, devoir par devoir.
- Les forums « Annonces » testés étaient vides (numdiscussions=0) : `get_discussion_posts` n'a pas été testé avec de vraies données.
- Les consignes des devoirs (`intro`) sont souvent vides : elles sont dans les PDF joints (`introattachments`).
- Noms de sections/activités : entités HTML décodées (`&amp;`).
- Jeton : la Console de DevTools ne montre pas toujours la redirection ; l'onglet Réseau avec « Preserve log »
  (en-tête `location` de `launch.php`) fonctionne.
- Claude Desktop installé depuis le Microsoft Store : la config est dans `%LOCALAPPDATA%\Claude-Data\claude_<id>\`, pas dans `%APPDATA%\Claude`.

## Variables d'environnement
MOODLE_URL (défaut ci-dessus), MOODLE_TOKEN (obligatoire, via `.env`), MOODLE_DOWNLOAD_DIR (défaut ~/Moodle), MOODLE_TZ (défaut Europe/Paris).

## Règles
- Ne jamais manipuler le mot de passe de l'utilisateur. Ne jamais commiter `.env` ni le jeton.
- Les outils restent en lecture seule.

## Pistes
Un outil pour télécharger tout un cours dans un dossier, un cache de get_course_contents, les quiz (mod_quiz_get_quizzes_by_courses).
