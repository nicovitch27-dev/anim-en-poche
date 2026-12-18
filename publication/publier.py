"""Publication quotidienne Anim en poche : 1 vidéo par créneau (12h et 18h à Paris, cf. config.json)
sur toutes les plateformes.

Lancé par .github/workflows/publier.yml (cron) ou à la main :
    python publication/publier.py --essai            # n'envoie rien, montre ce qui serait publié
    python publication/publier.py --forcer ziggy-ziggy --ignorer-heure
"""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import traceback
import unicodedata
from datetime import datetime
from pathlib import Path
from urllib.parse import quote
from zoneinfo import ZoneInfo

import requests

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI))
from plateformes import discord, meta, pinterest, tiktok, youtube  # noqa: E402
from miniature import generer_miniature, horizontale  # noqa: E402
from textes import textes  # noqa: E402

CONFIG = json.loads((ICI / "config.json").read_text())
REGISTRE = ICI / "publications.json"
# Fiches des vidéos, lues d'avance depuis un ordinateur (le site refuse GitHub Actions) :
# titre de la vidéo → {"lien": adresse de la fiche, "info": données de la fiche}. Refaite par fiches_maj.py.
FICHES = json.loads((ICI / "fiches.json").read_text()) if (ICI / "fiches.json").exists() else {}
PARIS = ZoneInfo("Europe/Paris")


# ---------- registre anti-doublon ----------

def lire_registre():
    if REGISTRE.exists():
        return json.loads(REGISTRE.read_text())
    return {"publiees": {}}


def ecrire_registre(reg):
    REGISTRE.write_text(json.dumps(reg, ensure_ascii=False, indent=2) + "\n")


# ---------- catalogue des vidéos (lu sur GitHub, sans tout télécharger) ----------

FICHIER_RE = re.compile(r"^(?:(\d+) - )?(.+?) - (YOUTUBE|TIKTOK)\.mp4$")


def catalogue():
    url = f"https://api.github.com/repos/{CONFIG['depot']}/git/trees/{quote(CONFIG['branche_videos'], safe='')}?recursive=1"
    entetes = {"Accept": "application/vnd.github+json"}
    if os.environ.get("GITHUB_TOKEN"):
        entetes["Authorization"] = f"Bearer {os.environ['GITHUB_TOKEN']}"
    r = requests.get(url, headers=entetes, timeout=60)
    r.raise_for_status()
    racine = CONFIG["dossier_videos"].rstrip("/") + "/"
    videos = {}
    for e in r.json()["tree"]:
        if e["type"] != "blob" or not e["path"].startswith(racine):
            continue
        morceaux = e["path"][len(racine):].split("/")
        if len(morceaux) != 2:
            continue
        dossier, nom = morceaux
        m = FICHIER_RE.match(nom)
        if not m:
            continue
        num, titre, fmt = m.groups()
        v = videos.setdefault(dossier, {"dossier": dossier, "numero": num, "titre": titre.strip()})
        v[fmt.lower()] = {"chemin": e["path"], "taille": e["size"]}
    return videos


def ordre(videos):
    prio = CONFIG["prioritaires"]

    def cle(v):
        if v["dossier"] in prio:
            return (0, prio.index(v["dossier"]), "")
        if v["numero"]:
            return (1, int(v["numero"]), "")
        return (2, 0, v["dossier"])

    return sorted(videos.values(), key=cle)


def url_brute(chemin):
    return f"https://raw.githubusercontent.com/{CONFIG['depot']}/{CONFIG['branche_videos']}/{quote(chemin)}"


def telecharger(chemin, dest):
    url = url_brute(chemin)
    with requests.get(url, stream=True, timeout=300) as r:
        r.raise_for_status()
        with open(dest, "wb") as f:
            for bloc in r.iter_content(1 << 20):
                f.write(bloc)
    return dest


def couverture(video, dest):
    """Image exacte à la 2e seconde (00:00:02)."""
    s = CONFIG["seconde_couverture"]
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-ss", f"00:00:{s:02d}", "-i", str(video),
         "-frames:v", "1", "-q:v", "2", str(dest)],
        check=True,
    )
    return dest


def miniature_youtube(titre, video, dest):
    """Miniature maison (fond Anim en poche + nom du jeu), sinon l'image à 2 s."""
    try:
        return generer_miniature.generer(titre, str(dest))
    except Exception:
        traceback.print_exc()
        return couverture(video, dest)


# ---------- miniature illustrée propre à chaque jeu (publication/miniatures/<dossier>.jpg) ----------

MINIATURES = ICI / "miniatures"
SECONDES_FIN = 1  # durée de l'image de fin : courte, pour ne pas faire décrocher avant la fin


def miniature_jeu(dossier):
    """Miniature verticale 1080x1920 du jeu (scène Gemini + titre), ou None si elle n'est pas encore faite."""
    f = MINIATURES / f"{dossier}.jpg"
    return f if f.exists() else None


MINIATURES_169 = ICI / "miniatures_169"


def miniature_169(dossier):
    """Miniature horizontale 1280x720 du jeu (faite sur l'ordinateur depuis la scène Gemini), ou None."""
    f = MINIATURES_169 / f"{dossier}.jpg"
    return f if f.exists() else None


def video_horizontale(vert, image_fin, dest):
    """Version 1920x1080 de la vidéo verticale (verticale centrée sur fond flouté), ou None en cas d'échec."""
    try:
        return horizontale.video_169(vert, dest, image_fin)
    except Exception:
        traceback.print_exc()
        return None


def url_miniature(dossier):
    return f"https://raw.githubusercontent.com/{CONFIG['depot']}/main/publication/miniatures/{quote(dossier)}.jpg"


def ajouter_image_de_fin(video, image, dest):
    """Ajoute la miniature en image fixe à la fin de la vidéo verticale (même taille, même cadence, son muet).
    En cas d'échec, renvoie la vidéo d'origine : la publication ne doit jamais bloquer pour ça."""
    try:
        info = subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height,r_frame_rate,sample_rate",
             "-of", "json", str(video)], check=True, capture_output=True, text=True).stdout
        flux = json.loads(info)["streams"]
        v = next(x for x in flux if x["codec_type"] == "video")
        a = next((x for x in flux if x["codec_type"] == "audio"), None)
        w, h, fps = v["width"], v["height"], v["r_frame_rate"]
        image_v = (f"[1:v]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1,"
                   f"fps={fps},format=yuv420p[fin];[0:v]setsar=1,format=yuv420p[deb]")
        cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(video),
               "-loop", "1", "-t", str(SECONDES_FIN), "-i", str(image)]
        if a:
            sr = a.get("sample_rate", "44100")
            cmd += ["-f", "lavfi", "-t", str(SECONDES_FIN), "-i", f"anullsrc=channel_layout=stereo:sample_rate={sr}",
                    "-filter_complex", f"{image_v};[0:a]aformat=sample_rates={sr}:channel_layouts=stereo[a0];"
                    "[deb][a0][fin][2:a]concat=n=2:v=1:a=1[v][a]", "-map", "[v]", "-map", "[a]",
                    "-c:a", "aac", "-b:a", "160k"]
        else:
            cmd += ["-filter_complex", f"{image_v};[deb][fin]concat=n=2:v=1:a=0[v]", "-map", "[v]"]
        cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-movflags", "+faststart", str(dest)]
        subprocess.run(cmd, check=True)
        return dest
    except Exception:
        traceback.print_exc()
        return video


PAGES_TIKTOK = "tiktok-videos"


def deposer_sur_pages(video, dossier):
    """Met la vidéo sur GitHub Pages (adresse vérifiée chez TikTok) pour que TikTok vienne la chercher.
    Ne garde que les 4 dernières. Renvoie l'adresse, ou None si elle n'est pas en ligne à temps
    (la vidéo part alors en fichier comme avant)."""
    try:
        racine = ICI.parent
        dest_dir = racine / PAGES_TIKTOK
        dest_dir.mkdir(exist_ok=True)
        anciens = sorted(dest_dir.glob("*.mp4"), key=lambda f: f.stat().st_mtime)
        for f in anciens[:-3]:
            subprocess.run(["git", "-C", str(racine), "rm", "-q", "--cached", "--ignore-unmatch", str(f)], check=False)
            f.unlink()
        nom = re.sub(r"[^a-z0-9-]", "", dossier.lower()) + ".mp4"
        (dest_dir / nom).write_bytes(Path(video).read_bytes())
        g = ["git", "-C", str(racine)]
        subprocess.run(g + ["config", "user.name", "anim-en-poche-bot"], check=True)
        subprocess.run(g + ["config", "user.email", "41898282+github-actions[bot]@users.noreply.github.com"], check=True)
        subprocess.run(g + ["add", "-A", PAGES_TIKTOK], check=True)
        subprocess.run(g + ["commit", "-q", "-m", f"Vidéo TikTok {dossier} sur Pages"], check=True)
        for _ in range(3):
            if subprocess.run(g + ["pull", "-q", "--rebase"]).returncode == 0 and \
               subprocess.run(g + ["push", "-q"]).returncode == 0:
                break
            time.sleep(10)
        url = f"{CONFIG['pages']}{PAGES_TIKTOK}/{nom}"
        taille = Path(video).stat().st_size
        for _ in range(40):  # GitHub Pages met 1 à 3 min à se reconstruire
            time.sleep(15)
            try:
                r = requests.head(url, timeout=20)
                if r.status_code == 200 and int(r.headers.get("Content-Length", 0)) == taille:
                    print(f"Vidéo en ligne pour TikTok : {url}")
                    return url
            except requests.RequestException:
                pass
        print("Vidéo pas encore en ligne sur Pages : envoi en fichier")
    except Exception:
        traceback.print_exc()
    return None


def duree(video):
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
        check=True, capture_output=True, text=True,
    ).stdout
    return float(out.strip())


# ---------- lien vers la fiche du jeu sur animenpoche.fr ----------

def _slug(s):
    # accents retirés ; les autres lettres hors ASCII (œ, æ) deviennent des tirets, comme sur le site
    s = "".join(c for c in unicodedata.normalize("NFD", s.lower()) if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "-", re.sub(r"['’]", "-", s)).strip("-")[:80]


ARTICLE_RE = re.compile(r"^(la|le|les|l|un|une|des)-")


_PLAN = {}


def _fiches_du_plan():
    """Adresses des fiches lues dans le plan du site (une seule lecture par lancement ; vide si le site refuse)."""
    if "fiches" not in _PLAN:
        fiches = {}
        try:
            plan = requests.get(f"{CONFIG['site']}/sitemap.xml", timeout=60).text
            # depuis le 09/12/2026, sitemap.xml est un index qui renvoie vers sitemap-jeux.xml, etc.
            for sous in re.findall(r"<sitemap>\s*<loc>([^<]+)</loc>", plan):
                plan += requests.get(sous, timeout=60).text
            for u in re.findall(r"<loc>([^<]+/jeux/[^/<]+/[^/<]+)</loc>", plan):
                fiches.setdefault(u.rsplit("/", 1)[1], u)
        except requests.RequestException:
            pass
        _PLAN["fiches"] = fiches
    return _PLAN["fiches"]


def lien_fiche(titre, direct=False):
    """Adresse de la fiche du jeu du même nom (même règle d'adresse que le site) : celle de fiches.json,
    sinon celle du plan du site ; à défaut, la page des vidéos."""
    if not direct and FICHES.get(titre, {}).get("lien"):
        return FICHES[titre]["lien"]
    # titres de vidéo différents du nom de la fiche (ou fiche hors plan du site), vérifiés à la main
    if titre in CONFIG.get("correspondances_fiches", {}):
        return f"{CONFIG['site']}/jeux/{CONFIG['correspondances_fiches'][titre]}"
    fiches = _fiches_du_plan()
    if not fiches:
        return CONFIG["lien_site"]
    s = _slug(titre)
    if s in fiches:
        return fiches[s]
    sans = ARTICLE_RE.sub("", s)
    pareil = next((u for k, u in fiches.items() if ARTICLE_RE.sub("", k) == sans), None)
    # sinon une variante du même jeu (« Les Refuges » → les-refuges-transport)
    return pareil or next((u for k, u in fiches.items() if k.startswith(s + "-")), CONFIG["lien_site"])


def metadonnees(titre):
    lien = lien_fiche(titre)
    # « : jeu… » en fin de titre est retiré par le site quand il range la vidéo sur la fiche du jeu
    long = f"{titre} : {CONFIG['suffixe_titre']}"
    description = (
        f"{titre} : {CONFIG['accroche']}\n"
        f"📄 Fiche complète gratuite, avec variantes et conseils d'animateur : {lien}\n\n"
        f"{CONFIG['pied']}\n\n{CONFIG['hashtags']}"
    )
    base = {"titre": long if len(long) <= 100 else titre[:100], "description": description, "lien": lien}
    try:
        base["reseaux"] = textes(titre, lien, CONFIG, FICHES.get(titre, {}).get("info"))  # textes propres à chaque réseau, tirés de la fiche
    except Exception:  # la fiche illisible ne bloque pas la publication : on garde le texte commun
        traceback.print_exc()
        base["reseaux"] = {}
    return base


def pour(meta_, reseau):
    """Titre, description et lien pour un réseau donné (texte commun si la fiche n'a pas pu être lue)."""
    return {**meta_, **meta_.get("reseaux", {}).get(reseau, {})}


def playlist_de(meta_):
    """Titre et description de la playlist YouTube de la famille du jeu (lue dans l'adresse de sa fiche)."""
    morceaux = meta_["lien"].split("/jeux/")
    famille = CONFIG["familles"].get(morceaux[1].split("/")[0]) if len(morceaux) == 2 else None
    if not famille:
        return None
    return (f"{famille} pour enfants : les règles en vidéo",
            f"{famille} pour animer un groupe en accueil de loisirs, en périscolaire, à l'école ou en colo. "
            f"Toutes les fiches gratuites : {CONFIG['site']}/jeux")


def ranger_dans_playlist(vid, meta_):
    pl = playlist_de(meta_)
    if not pl:
        return ""
    tok = youtube.jeton()
    youtube.ajouter_a_playlist(vid, youtube.playlist(*pl, tok), tok)
    return f"(playlist « {pl[0]} »)"


# ---------- programme principal ----------

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--essai", action="store_true", help="ne publie rien")
    ap.add_argument("--forcer", help="dossier à publier (ex. ziggy-ziggy)")
    ap.add_argument("--ignorer-heure", action="store_true")
    ap.add_argument("--plateformes", help="limiter à certaines plateformes, ex. instagram,facebook")
    ap.add_argument("--refaire-miniature", metavar="DOSSIER",
                    help="remplace la miniature YouTube d'une vidéo déjà publiée")
    args = ap.parse_args()

    if args.refaire_miniature:
        dossiers = args.refaire_miniature.replace(",", " ").split()
        if dossiers == ["toutes"]:
            dossiers = [d for d in lire_registre()["publiees"] if miniature_169(d)]
        return max(refaire_miniature(d) for d in dossiers)

    maintenant = datetime.now(PARIS)
    aujourdhui = maintenant.date().isoformat()
    reg = lire_registre()

    # Créneau en cours : la dernière heure de publication passée. Un créneau raté (GitHub en retard)
    # est rattrapé tant que le suivant n'a pas commencé, puis abandonné.
    heures = sorted(CONFIG["heures_paris"])
    passees = [h for h in heures if h <= maintenant.hour]
    if not passees and not args.ignorer_heure:
        print(f"Il est {maintenant:%H:%M} à Paris : pas l'heure de publier.")
        return 0
    creneau = passees[-1] if passees else heures[0]
    # les publications d'avant les créneaux étaient toutes à 18h
    faits = {p.get("creneau", 18) for p in reg["publiees"].values() if p.get("date") == aujourdhui}
    if not args.forcer and creneau in faits:
        print(f"La vidéo de {creneau}h a déjà été publiée aujourd'hui.")
        return 0

    videos = ordre(catalogue())
    if args.forcer:
        choix = next((v for v in videos if v["dossier"] == args.forcer), None)
        if not choix:
            print(f"Dossier introuvable : {args.forcer}")
            return 1
    else:
        choix = next((v for v in videos if v["dossier"] not in reg["publiees"]), None)
    restantes = sum(1 for v in videos if v["dossier"] not in reg["publiees"])
    if not choix:
        discord.envoyer("📭 **Anim en poche** : plus aucune vidéo à publier, ajoute-en dans le dépôt !")
        return 0

    meta_ = metadonnees(choix["titre"])
    print(f"Vidéo de {creneau}h : {choix['dossier']} — {meta_['titre']}  ({restantes} restantes)")
    print(meta_["description"])
    for nom, t in meta_.get("reseaux", {}).items():
        print(f"\n----- {nom} -----\nTitre : {t['titre']}\n{t['description']}")
    if args.essai:
        print(f"\nMiniature illustrée : {miniature_jeu(choix['dossier']) or 'aucune (image à 2 s)'}")
        print(f"Vidéo YouTube : {'fichier horizontal' if 'youtube' in choix else 'fabriquée depuis la verticale (fond flouté)'}"
              f", miniature horizontale : {miniature_169(choix['dossier']) or 'fond + nom du jeu'}")
        print("\nMode essai : rien n'est publié.")
        return 0

    resultats = {}
    pl = dict(CONFIG["plateformes"])
    if args.plateformes:
        voulues = {x.strip() for x in args.plateformes.split(",") if x.strip()}
        pl = {k: (v and k in voulues) for k, v in pl.items()}
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        horiz = vert = None
        mini169 = miniature_169(choix["dossier"])
        if "youtube" in choix:
            horiz = telecharger(choix["youtube"]["chemin"], tmp / "horizontal.mp4")
        mini = miniature_jeu(choix["dossier"])
        url_video_v = url_brute(choix["tiktok"]["chemin"]) if "tiktok" in choix else None
        if "tiktok" in choix:
            vert = telecharger(choix["tiktok"]["chemin"], tmp / "vertical.mp4")
            couverture(vert, tmp / "couverture_916.jpg")
            if mini:
                # miniature illustrée : couverture partout + 1 s d'image de fin sur la vidéo verticale
                (tmp / "couverture_916.jpg").write_bytes(mini.read_bytes())
                fini = ajouter_image_de_fin(vert, mini, tmp / "vertical_fin.mp4")
                if fini != vert:
                    vert = fini
                    # Instagram garde la vidéo d'origine par son adresse GitHub : l'envoi direct de la vidéo
                    # modifiée est refusé (ProcessingFailedError, 14/12/2026). La couverture illustrée reste.
            if horiz is None and pl.get("youtube"):
                # vidéo tournée en vertical seulement : version 16:9 sur fond flouté pour YouTube classique
                horiz = video_horizontale(tmp / "vertical.mp4", mini169, tmp / "horizontal.mp4")
        if horiz:
            if mini169:
                (tmp / "couverture_169.jpg").write_bytes(mini169.read_bytes())
            else:
                miniature_youtube(choix["titre"], horiz, tmp / "couverture_169.jpg")
        print(f"Miniature illustrée : {'oui' if mini else 'non (image à 2 s)'}")
        cov_h = tmp / "couverture_169.jpg" if horiz else None
        cov_v = tmp / "couverture_916.jpg" if vert else None
        url_cov = url_miniature(choix["dossier"]) if mini else None

        def lancer(nom, actif, fn, *a):
            if not actif:
                return
            if any(x is None for x in a[:1]):
                resultats[nom] = {"ok": False, "erreur": "fichier vidéo absent pour ce format"}
                return
            try:
                resultats[nom] = {"ok": True, **(fn(*a) or {})}
            except Exception as e:  # une plateforme en panne ne bloque pas les autres
                traceback.print_exc()
                resultats[nom] = {"ok": False, "erreur": str(e)[:400]}

        if horiz is None and pl.get("youtube"):
            # Beaucoup de dossiers n'ont que la version verticale : on publie le Short seul, sans erreur.
            print("ℹ️ youtube : version horizontale impossible à fabriquer, seul le Short est publié.")
            pl["youtube"] = False
        lancer("youtube", pl["youtube"], youtube.publier, horiz, cov_h, pour(meta_, "youtube"), CONFIG)
        if resultats.get("youtube", {}).get("ok"):
            try:
                note = ranger_dans_playlist(resultats["youtube"]["id"], meta_)
                resultats["youtube"]["note"] = f"{resultats['youtube'].get('note', '')} {note}".strip()
            except Exception as e:
                traceback.print_exc()
                resultats["youtube"]["note"] = f"{resultats['youtube'].get('note', '')} (playlist refusée : {str(e)[:120]})".strip()
        lancer("youtube_short", pl["youtube_short"], youtube.publier, vert, cov_v if mini else None, pour(meta_, "youtube_short"), CONFIG)
        url_tiktok = deposer_sur_pages(vert, choix["dossier"]) if (pl["tiktok"] and vert and not args.essai) else None
        lancer("tiktok", pl["tiktok"], tiktok.publier, vert, pour(meta_, "tiktok"), url_tiktok)
        lancer("instagram", pl["instagram"], meta.instagram, vert, pour(meta_, "instagram"), CONFIG,
               url_video_v, url_cov)
        lancer("facebook", pl["facebook"], meta.facebook, vert, cov_v, duree(vert) if vert else 0, pour(meta_, "facebook"), CONFIG)
        lancer("pinterest", pl["pinterest"], pinterest.publier, vert, pour(meta_, "pinterest"), CONFIG,
               url_brute(choix["tiktok"]["chemin"]) if vert else None, url_cov)

    reussites = [k for k, v in resultats.items() if v["ok"]]
    deja = choix["dossier"] in reg["publiees"]
    if reussites:
        entree = reg["publiees"].setdefault(choix["dossier"], {"date": aujourdhui, "creneau": creneau, "titre": choix["titre"], "resultats": {}})
        entree["resultats"].update(resultats)  # un rattrapage garde la date d'origine
        ecrire_registre(reg)

    lignes = [f"🎬 **{meta_['titre']}** (`{choix['dossier']}`) — {restantes - (1 if reussites and not deja else 0)} vidéos restantes"]
    for k, v in resultats.items():
        if v["ok"]:
            lignes.append(f"✅ {k} {v.get('lien', '')} {v.get('note', '')}".rstrip())
        else:
            lignes.append(f"❌ {k} : {v['erreur']}")
    if not reussites and not deja:
        lignes.append("⚠️ Rien n'a marché : la vidéo n'est pas consommée, elle sera retentée.")
    discord.envoyer("\n".join(lignes))
    for k, v in resultats.items():
        if v.get("a_faire"):
            discord.envoyer(v["a_faire"])

    return 0 if reussites else 1


def refaire_miniature(dossier):
    entree = lire_registre()["publiees"].get(dossier, {})
    vid = entree.get("resultats", {}).get("youtube", {}).get("id")
    if not vid:
        print(f"Pas de vidéo YouTube enregistrée pour {dossier}")
        return 1
    with tempfile.TemporaryDirectory() as tmp:
        image = miniature_169(dossier)  # nouvelle miniature illustrée si elle existe
        image = str(image) if image else generer_miniature.generer(entree["titre"], str(Path(tmp) / "miniature.jpg"))
        note = youtube.miniature(vid, image)
    discord.envoyer(f"🖼️ Miniature YouTube de **{entree['titre']}** : {note} https://youtu.be/{vid}")
    return 0 if "ok" in note else 1


if __name__ == "__main__":
    sys.exit(main())
