"""Analyse des hashtags et mots-clés des vidéos YouTube qui marchent sur l'animation enfants, en France.
API officielle YouTube (search.list : 100 unités par recherche, videos.list : 1 unité par paquet de 50).
    python publication/hashtags_youtube.py → écrit sur la sortie un CSV des hashtags et tags, pondérés par les vues
"""
import collections
import csv
import re
import sys

import requests

from plateformes import youtube

API = "https://www.googleapis.com/youtube/v3"
RECHERCHES = ["jeu pour enfants animateur", "jeux centre de loisirs", "jeux colo", "BAFA",
              "jeu sans matériel enfants", "jeux de cour récréation"]
HASHTAG = re.compile(r"#([\wÀ-ÿ]+)")
SUJET = re.compile(r"\bjeux?\b|animat|bafa|colo\b|centre de loisirs|récré|recre|périscolaire", re.I)
HORS = re.compile(r"comptine|chanson|film complet|dessin anim|karaok", re.I)


def main():
    tok = youtube.jeton()
    h = {"Authorization": f"Bearer {tok}"}
    ids = {}
    for q in RECHERCHES:
        r = requests.get(f"{API}/search", headers=h, timeout=60, params={
            "part": "id", "q": q, "type": "video", "maxResults": 50, "regionCode": "FR",
            "relevanceLanguage": "fr", "order": "viewCount", "publishedAfter": "2025-06-01T00:00:00Z"})
        r.raise_for_status()
        for it in r.json().get("items", []):
            ids.setdefault(it["id"]["videoId"], q)
    vids = list(ids)
    gardees = 0
    poids_h, nb_h, poids_t, nb_t, courts = (collections.Counter() for _ in range(5))
    for i in range(0, len(vids), 50):
        r = requests.get(f"{API}/videos", headers=h, timeout=60, params={
            "part": "snippet,statistics,contentDetails", "id": ",".join(vids[i:i + 50])})
        r.raise_for_status()
        for v in r.json().get("items", []):
            sn, vues = v["snippet"], int(v.get("statistics", {}).get("viewCount", 0))
            if sn.get("defaultAudioLanguage", sn.get("defaultLanguage", "fr"))[:2] not in ("fr", ""):
                continue
            texte = sn.get("title", "") + " " + sn.get("description", "")[:300]
            if not SUJET.search(texte) or HORS.search(texte):
                continue
            gardees += 1
            tags_h = {t.lower() for t in HASHTAG.findall(sn.get("title", "") + " " + sn.get("description", ""))}
            for t in tags_h:
                poids_h[t] += vues
                nb_h[t] += 1
            for t in {t.lower() for t in sn.get("tags", [])}:
                poids_t[t] += vues
                nb_t[t] += 1
    w = csv.writer(sys.stdout)
    w.writerow(["type", "mot", "videos", "vues_cumulees"])
    for t, p in poids_h.most_common(150):
        w.writerow(["hashtag", t, nb_h[t], p])
    for t, p in poids_t.most_common(150):
        w.writerow(["tag", t, nb_t[t], p])
    print(f"# {len(vids)} vidéos trouvées, {gardees} gardées (jeux et animation)", file=sys.stderr)


if __name__ == "__main__":
    main()
