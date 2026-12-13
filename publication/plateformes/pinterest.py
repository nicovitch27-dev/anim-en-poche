"""Pinterest API v5 : Épingle vidéo (si l'accès API est accordé), sinon kit manuel sur Discord."""
import os
import time

import requests

API = "https://api.pinterest.com/v5"


def publier(video, meta, config, url_video=None, url_couverture=None):
    tok, board = os.environ.get("PINTEREST_TOKEN"), config.get("pinterest_board_id")
    if not tok or not board:
        return {"note": "(manuel : kit envoyé sur Discord)", "a_faire": (
            "📌 **Pinterest** (à poster à la main, 2 min) :\n"
            f"1. Télécharge la vidéo : {url_video or '(voir le dépôt)'}\n"
            "2. Appli Pinterest → **+** → **Épingle** → choisis la vidéo\n"
            + (f"   Couverture à choisir : {url_couverture}\n" if url_couverture else "") +
            f"3. **Titre** : `{meta['titre']}`\n"
            f"4. **Lien** : `{meta['lien']}`\n"
            "5. **Description** : colle le bloc ci-dessous, choisis le tableau, puis **Publier**\n"
            f"```\n{meta['description']}\n```")}
    h = {"Authorization": f"Bearer {tok}"}
    m = requests.post(f"{API}/media", headers=h, json={"media_type": "video"}, timeout=60)
    m.raise_for_status()
    m = m.json()
    with open(video, "rb") as f:
        u = requests.post(m["upload_url"], data=m["upload_parameters"], files={"file": f}, timeout=900)
    u.raise_for_status()
    for _ in range(40):
        time.sleep(10)
        etat = requests.get(f"{API}/media/{m['media_id']}", headers=h, timeout=30).json().get("status")
        if etat == "succeeded":
            break
        if etat == "failed":
            raise RuntimeError("Pinterest n'a pas pu traiter la vidéo")
    p = requests.post(f"{API}/pins", headers=h, timeout=60, json={
        "board_id": board, "title": meta["titre"], "description": meta["description"][:500],
        "link": meta["lien"], "alt_text": f"Règles du jeu {meta['titre']} expliquées en vidéo",
        "media_source": {"source_type": "video_id", "media_id": m["media_id"],
                         **({"cover_image_url": url_couverture} if url_couverture
                            else {"cover_image_key_frame_time": config["seconde_couverture"]})}})
    if not p.ok:
        raise RuntimeError(f"Épingle refusée : {p.text[:300]}")
    return {"id": p.json()["id"], "lien": f"https://pinterest.com/pin/{p.json()['id']}"}
