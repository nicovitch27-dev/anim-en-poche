"""Demande à TikTok ce que sont devenus les derniers envois (lecture seule, rien n'est publié)."""
import json
import os
import sys
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).parent))
from plateformes import tiktok  # noqa: E402

reg = json.loads((Path(__file__).parent / "publications.json").read_text(encoding="utf-8"))
envois = [(k, v["resultats"]["tiktok"]["id"]) for k, v in reg["publiees"].items()
          if v.get("resultats", {}).get("tiktok", {}).get("id")][-8:]
envois += [(k, v["id"]) for k, v in list(reg["carrousels"].items())[-2:]]
# Identifiants en plus, passés à la main (ETAT_IDS="nom=id,nom=id") : envois écrasés dans le registre
for paire in filter(None, os.environ.get("ETAT_IDS", "").split(",")):
    nom, _, pid = paire.partition("=")
    envois.append((nom.strip(), pid.strip()))
tok, _ = tiktok.jeton()
h = {"Authorization": f"Bearer {tok}", "Content-Type": "application/json; charset=UTF-8"}
for nom, pid in envois:
    r = requests.post(f"{tiktok.API}/post/publish/status/fetch/", headers=h, json={"publish_id": pid}, timeout=30).json()
    print(nom, json.dumps(r.get("data")), r.get("error", {}).get("code"), r.get("error", {}).get("message"))

# Ce que TikTok dit du compte (droit de publier, limites) : lecture seule
r = requests.post(f"{tiktok.API}/post/publish/creator_info/query/", headers=h, timeout=30)
print("compte", r.status_code, r.text[:600])
