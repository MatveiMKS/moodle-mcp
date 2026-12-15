# moodle-unice : serveur MCP pour le LMS de l'Université Côte d'Azur

Connecte Claude (ou tout client MCP) à `https://lms.univ-cotedazur.fr/2026` via l'API web services de Moodle.

## Installation en un prompt

Ouvrez **Claude Code** (ou un autre agent de code qui a accès au terminal : Codex, Cursor…) et collez ce message :

```text
Installe pour moi le serveur MCP Moodle de l'Université Côte d'Azur : clone https://github.com/MatveiMKS/moodle-mcp puis suis exactement les instructions de son fichier AGENTS.md. Dis-moi au fur et à mesure ce que je dois faire moi-même.
```

C'est tout. L'agent clone le dépôt dans `~/moodle-mcp`, installe ce qu'il faut et l'ajoute à Claude Code et à Claude Desktop. Il ne vous demandera que deux choses :
1. récupérer votre jeton Moodle dans le navigateur (environ 1 minute, il vous guide pas à pas) ;
2. redémarrer Claude Desktop à la fin.

Il ne vous demande jamais votre mot de passe. Un simple chat sans accès au terminal (claude.ai, onglet Chat de Claude Desktop) ne peut pas faire l'installation.

## Outils

| Outil | Rôle |
|---|---|
| `get_site_info` | Vérifie la connexion (utilisateur, version) |
| `list_courses` | Cours où vous êtes inscrit |
| `get_course_contents` | Sections, activités et fichiers d'un cours |
| `get_upcoming_deadlines` | Échéances des N prochains jours, tous cours confondus |
| `get_assignments` | Devoirs, dates et consignes |
| `get_submission_status` | État de remise, note et commentaire d'un devoir |
| `get_grades` | Carnet de notes d'un cours |
| `get_forum_discussions` / `get_discussion_posts` | Annonces et forums |
| `search_files` | Cherche un fichier par nom dans vos cours |
| `download_file` | Télécharge un fichier et renvoie son texte (PDF, txt, code…) |

Tous les outils sont en lecture seule : le serveur ne remet rien et ne poste rien.

## Installation manuelle

### 1. Environnement

```bash
python3 -m venv .venv                                         # Windows : python -m venv .venv
.venv/bin/python -m pip install -r requirements.txt          # Windows : .venv\Scripts\python -m pip install -r requirements.txt
```

Python 3.10 ou plus (sur Mac, utilisez `python3`, et attention : celui d'Apple est souvent en 3.9, trop ancien). Le SDK `mcp` est épinglé en version 1.x (la 2.x a renommé FastMCP). Dans la suite, `PY` désigne le Python du venv.

### 2. Obtenir votre jeton

Le LMS passe par le SSO de l'université : le jeton s'obtient en « lançant l'appli mobile » depuis votre navigateur connecté.

1. Connectez-vous au LMS dans Chrome ou Edge.
2. Lancez `PY configure.py url` pour afficher l'adresse à ouvrir.
3. Ouvrez un nouvel onglet, appuyez sur **F12**, allez dans l'onglet **Réseau** (Network) et cochez **Preserve log**.
4. Ouvrez l'adresse dans cet onglet. Cliquez sur la requête **launch.php**, puis copiez l'en-tête de réponse **location** (`moodlemobile://token=…`).
5. Enregistrez-le dans `.env` (le jeton n'est pas affiché) et vérifiez :
   ```bash
   PY configure.py token "moodlemobile://token=…"
   PY configure.py check
   ```

Autre possibilité : si la page Profil > Préférences > Clés de sécurité (`/user/managetoken.php`) affiche une clé « Moodle mobile web service », `PY configure.py token "<clé>"` l'accepte aussi.

Le jeton donne accès à votre compte Moodle comme l'appli mobile. Il reste dans `.env`, qui est ignoré par git : ne le partagez pas. Pour le révoquer, utilisez la page « Clés de sécurité ».

### 3a. Utilisation locale (Claude Desktop, Claude Code)

**Claude Desktop :** `PY configure.py desktop` ajoute le serveur au bon `claude_desktop_config.json`, après en avoir fait une sauvegarde. Il gère macOS, Linux (Claude Desktop n'y existe qu'en version non officielle), Windows avec l'installeur classique (`%APPDATA%\Claude`) et Windows avec la version du Microsoft Store (`%LOCALAPPDATA%\Claude-Data\claude_<id>`). Quittez complètement Claude Desktop (icône de la barre des tâches, Quitter), puis rouvrez-le.

**Claude Code :** `PY configure.py claude-code` affiche la commande `claude mcp add …` à lancer.

Aucun des deux n'a besoin du jeton dans sa config : `server.py` lit `.env` à côté de lui.

### 3b. Connecteur distant (claude.ai web et mobile)

```bash
MOODLE_TOKEN=votre_jeton python server.py --http --host 0.0.0.0 --port 8000
```

Le point d'accès MCP est `http://<hôte>:8000/mcp`. Il faut l'exposer en HTTPS (Render, Fly.io, un VPS, ou un tunnel `cloudflared` pour tester), puis l'ajouter dans les paramètres de Claude, rubrique Connecteurs, avec « Ajouter un connecteur personnalisé ».

⚠️ Ce mode n'a pas d'authentification. Quiconque connaît l'URL lit votre Moodle avec votre jeton. Ne l'exposez pas publiquement tel quel : gardez l'URL secrète et temporaire, ou placez-le derrière un proxy authentifié (par exemple Cloudflare Access). L'usage local (3a) n'a pas ce problème.

## Renouveler le jeton

Le jeton finit par ne plus marcher : durée de validité fixée par l'université (visible dans la colonne « valide jusqu'au » de Profil > Préférences > Clés de sécurité, `/user/managetoken.php`), révocation sur cette page, changement de mot de passe, ou **nouvelle année universitaire**. Les outils renvoient alors « Jeton Moodle invalide », avec la marche à suivre.

**Le plus simple :** demandez à votre agent « Renouvelle mon jeton Moodle en suivant AGENTS.md ».

**À la main**, depuis le dossier du serveur (`PY` = Python du venv) :

```bash
PY configure.py url                     # ouvrir l'adresse comme à l'installation (onglet Réseau, en-tête location)
PY configure.py token "moodlemobile://token=…"
PY configure.py check
```

Aucune config Claude n'est à modifier : seul `.env` change. Redémarrez Claude Desktop (ou ouvrez une nouvelle session Claude Code) pour que le serveur relise le jeton.

**Nouvelle année universitaire :** l'adresse du LMS contient l'année (`/2026`). Quand la nouvelle plateforme ouvre (par exemple `/2027`), l'ancien jeton n'y est pas valable. Lancez d'abord `PY configure.py site https://lms.univ-cotedazur.fr/2027`, puis les trois commandes ci-dessus.

## Dépannage

| Erreur | Cause probable |
|---|---|
| `invalidtoken` / « Jeton Moodle invalide » | Jeton expiré, révoqué, ou d'une autre année : voir « Renouveler le jeton » |
| `nopermissiontoviewgrades` | Le carnet de notes est caché aux étudiants. `get_grades` lit alors les notes des devoirs |
| `webservicesnotenabled` / `enablewsdescription` | Web services désactivés : seul le service mobile est utilisable, passez par l'option B |
| `accessexception` sur un outil | Fonction non autorisée par le service mobile pour votre rôle |
| Téléchargement refusé | Le fichier n'est pas visible pour vous, ou l'URL ne vient pas du LMS |

## Licence

MIT, voir [LICENSE](LICENSE).
