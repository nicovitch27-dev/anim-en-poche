"""Statistiques publiques des vidéos YouTube publiées (vues, j'aime, commentaires), lues avec l'accès
déjà utilisé pour publier. Coût : 1 unité de quota par paquet de 50 vidéos.
    python publication/stats_youtube.py   → écrit stats_youtube.csv
"""
import csv
import sys

import requests

import publier
from plateformes import youtube

API = "https://www.googleapis.com/youtube/v3"


def main():
    reg = publier.lire_registre()["publiees"]
    lignes = []
    for dossier, e in reg.items():
        for fmt in ("youtube", "youtube_short"):
            vid = e.get("resultats", {}).get(fmt, {}).get("id")
            if vid:
                lignes.append({"dossier": dossier, "format": fmt, "id": vid, "date": e.get("date"),
                               "creneau": e.get("creneau", 18)})
    tok = youtube.jeton()
    par_id = {}
    for i in range(0, len(lignes), 50):
        ids = ",".join(l["id"] for l in lignes[i:i + 50])
        r = requests.get(f"{API}/videos", params={"part": "snippet,statistics,contentDetails", "id": ids},
                         headers={"Authorization": f"Bearer {tok}"}, timeout=60)
        r.raise_for_status()
        for it in r.json().get("items", []):
            par_id[it["id"]] = it
    champs = ["dossier", "format", "id", "date", "creneau", "titre", "duree", "vues", "jaime", "commentaires", "tags"]
    w = csv.DictWriter(sys.stdout, fieldnames=champs)
    w.writeheader()
    for l in lignes:
        it = par_id.get(l["id"], {})
        st = it.get("statistics", {})
        w.writerow({**l, "titre": it.get("snippet", {}).get("title", ""),
                    "duree": it.get("contentDetails", {}).get("duration", ""),
                    "vues": st.get("viewCount", ""), "jaime": st.get("likeCount", ""),
                    "commentaires": st.get("commentCount", ""),
                    "tags": "|".join(it.get("snippet", {}).get("tags", []))})


if __name__ == "__main__":
    main()
