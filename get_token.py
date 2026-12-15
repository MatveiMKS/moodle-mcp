"""
Récupère un jeton web service Moodle quand la connexion passe par le SSO
(CAS / Shibboleth) de l'université, sans jamais manipuler votre mot de passe.

Principe : on simule le lancement de l'appli mobile Moodle. Moodle renvoie
le jeton dans une redirection vers moodlemobile://token=<base64>, que le
navigateur ne sait pas ouvrir : il suffit de copier cette adresse.

Usage :
  python get_token.py                # affiche l'URL à ouvrir
  python get_token.py "moodlemobile://token=XXXX"   # décode le jeton
"""

import base64
import hashlib
import os
import random
import sys

MOODLE_URL = os.environ.get("MOODLE_URL", "https://lms.univ-cotedazur.fr/2026").rstrip("/")


def launch_url() -> str:
    passport = random.randint(100000, 999999)
    return (
        f"{MOODLE_URL}/admin/tool/mobile/launch.php"
        f"?service=moodle_mobile_app&passport={passport}&urlscheme=moodlemobile"
    )


def decode(raw: str) -> str:
    raw = raw.strip().strip('"').strip("'")
    if "token=" in raw:
        raw = raw.split("token=", 1)[1]
    raw = raw.split("&")[0].split("#")[0]
    raw += "=" * (-len(raw) % 4)
    decoded = base64.b64decode(raw).decode()
    # format : <signature>:::<token>[:::<privatetoken>]
    parts = decoded.split(":::")
    if len(parts) < 2:
        raise ValueError(f"Format inattendu : {decoded!r}")
    signature, token = parts[0], parts[1]
    # La signature est md5(siteurl + passport) : on ne peut pas la vérifier sans le passport,
    # mais on contrôle au moins sa forme.
    if len(signature) != 32:
        print("Attention : signature inattendue, vérifiez l'URL copiée.", file=sys.stderr)
    return token


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("1. Connectez-vous au LMS dans votre navigateur.")
        print("2. Ouvrez cette adresse dans le même navigateur :\n")
        print("   " + launch_url() + "\n")
        print("3. Le navigateur essaie d'ouvrir un lien « moodlemobile://token=… » et échoue.")
        print("   Copiez ce lien (barre d'adresse, message d'erreur, ou onglet Réseau des outils")
        print("   de développement : dernière requête, en-tête Location).")
        print('4. Lancez : python get_token.py "moodlemobile://token=…"')
    else:
        print(decode(sys.argv[1]))
