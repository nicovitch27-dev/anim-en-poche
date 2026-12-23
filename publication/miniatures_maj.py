"""Pose les miniatures illustrées sur les vidéos déjà en ligne (YouTube, Short, Facebook).

Reprenable : ce qui est fait est noté dans miniatures_posees.json. Ne publie et ne supprime aucune vidéo.
YouTube : 50 unités de quota par miniature, d'où --max-youtube ; au premier refus de limite, on s'arrête là.
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

import requests

ICI = Path(__file__).parent
sys.path.insert(0, str(ICI))
from plateformes import discord, youtube  # noqa: E402

ETAT = ICI / "miniatures_posees.json"
CONFIG = json.loads((ICI / "config.json").read_text(encoding="utf-8"))


def facebook(vid, image):
    with open(image, "rb") as f:
        r = requests.post(f"https://graph.facebook.com/{CONFIG['graph_version']}/{vid}/thumbnails",
                          headers={"Authorization": f"OAuth {os.environ['META_PAGE_TOKEN']}"},
                          data={"is_preferred": "true"}, files={"source": ("couverture.jpg", f, "image/jpeg")}, timeout=120)
    return "(miniature ok)" if r.ok and r.json().get("success", True) else f"(miniature refusée : {r.text[:250]})"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dossiers", default="", help="séparés par des virgules (vide = toutes)")
    ap.add_argument("--reseaux", default="youtube,youtube_short,facebook")
    ap.add_argument("--max-youtube", type=int, default=110)
    a = ap.parse_args()
    publiees = json.loads((ICI / "publications.json").read_text(encoding="utf-8"))["publiees"]
    etat = json.loads(ETAT.read_text(encoding="utf-8")) if ETAT.exists() else {}
    choix = [d.strip() for d in a.dossiers.split(",") if d.strip()] or list(publiees)
    tok, yt, bilan, refus, stop = None, 0, {}, [], set()
    for d in choix:
        res = publiees[d]["resultats"]
        for reseau in a.reseaux.split(","):
            vid = res.get(reseau, {}).get("id")
            famille = "facebook" if reseau == "facebook" else "youtube"
            # Short publié avec la miniature illustrée : toute la série récente l'a déjà partout
            if not vid or reseau in etat.get(d, []) or famille in stop or "miniature ok" in res.get("youtube_short", {}).get("note", ""):
                continue
            image = ICI / ("miniatures_169" if reseau == "youtube" else "miniatures") / f"{d}.jpg"
            if not image.exists():
                refus.append(f"{d} {reseau} : pas d'image")
                continue
            if famille == "youtube":
                if yt >= a.max_youtube:
                    stop.add(famille)
                    continue
                yt += 1
                tok = tok or youtube.jeton()
                note = youtube.miniature(vid, image, tok)
            else:
                note = facebook(vid, image)
            print(d, reseau, note, flush=True)
            if "ok" in note.split(":")[0]:
                etat.setdefault(d, []).append(reseau)
                bilan[reseau] = bilan.get(reseau, 0) + 1
                ETAT.write_text(json.dumps(etat, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            else:
                refus.append(f"{d} {reseau}")
                if any(m in note.lower() for m in ("quota", "ratelimit", "too many", "request limit", "oauth")):
                    stop.add(famille)
            time.sleep(1)
    texte = f"🖼️ Miniatures posées sur les vidéos en ligne : {bilan or 'aucune'}" + (f" ; refus : {len(refus)}" if refus else "")
    print(texte, refus)
    discord.envoyer(texte)


if __name__ == "__main__":
    main()
