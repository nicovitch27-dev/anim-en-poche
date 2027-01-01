"""Fabrique les carrousels TikTok à partir des fiches bricolage du site (data/bricolages/27-lot-*.json).

Même mise en page que les carrousels de novembre 2026 : rien dans les 260 px du haut ni sous les boutons de droite.
Un bricolage déjà utilisé dans un carrousel n'est pas repris : relancer le script après un nouveau lot de fiches
fabrique seulement les carrousels en plus.

    python3 outils/carrousels_bricolages.py --essai     (montre la répartition)
    python3 outils/carrousels_bricolages.py
"""
import json
import re
import sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

ICI = Path(__file__).resolve().parent
DEPOT = ICI.parent
SITE = Path.home() / "Documents/anim-en-poche-web"
CARROUSELS = DEPOT / "carrousels"
L, H = 1080, 1920
FOND, ENCRE, BLEU, BRIQUE, OCRE = "#FDFCF8", "#1C1A17", "#1F5F70", "#C8532D", "#E8B12C"
MINI = 6  # bricolages au moins par carrousel

# clé : (étiquette, suite du titre, emoji, thèmes du site, période, son TikTok, hashtags). Les fêtes d'abord.
GROUPES = {
    "noel-bis": ("NOËL", "de Noël", "🎄", ["noel"], ["11-15", "12-23"], "Noël", "#noel #bricolagenoel"),
    "halloween-bis": ("HALLOWEEN", "d'Halloween", "🎃", ["halloween"], ["10-01", "11-10"], "Halloween", "#halloween #bricolagehalloween"),
    "paques": ("PÂQUES", "de Pâques", "🐣", ["paques"], ["02-25", "03-28"], "printemps", "#paques #bricolagepaques"),
    "carnaval-bis": ("CARNAVAL", "de carnaval", "🎭", ["carnaval"], ["01-25", "03-10"], "carnaval", "#carnaval #masque"),
    "cadeaux": ("CADEAUX", "à offrir en cadeau", "💝", ["fete-des-familles"], ["05-10", "06-20"], "maman", "#fetedesmeres #fetedesperes"),
    "grand-froid": ("HIVER", "d'hiver et du Grand Nord", "❄️", ["hiver", "grand-nord"], ["12-01", "02-28"], "hiver", "#hiver #neige"),
    "ferme": ("LA FERME", "sur les animaux de la ferme", "🐮", ["ferme"], None, "farm", "#ferme #animaux"),
    "mer": ("LA MER", "sur les animaux de la mer", "🐙", ["ocean", "eau"], None, "ocean", "#mer #ocean"),
    "savane": ("SAVANE ET JUNGLE", "de la savane et de la jungle", "🦁", ["savane", "jungle", "afrique"], None, "jungle", "#savane #jungle"),
    "foret": ("LA FORÊT", "sur la forêt", "🦊", ["foret"], None, "forest", "#foret #nature"),
    "oiseaux": ("OISEAUX", "d'oiseaux", "🦉", ["oiseaux"], None, "birds", "#oiseaux #nature"),
    "petites-betes": ("PETITES BÊTES", "sur les petites bêtes", "🐞", ["petites-betes"], None, "nature", "#insectes #nature"),
    "jardin-bis": ("PRINTEMPS", "de printemps et de jardin", "🌷", ["printemps", "jardin", "poisson-d-avril"], ["03-01", "06-10"], "printemps", "#printemps #jardin"),
    "vacances": ("L'ÉTÉ", "pour l'été", "☀️", ["ete", "camping"], ["06-15", "08-31"], "été", "#ete #vacances"),
    "automne-bis": ("AUTOMNE", "d'automne", "🍂", ["automne"], ["09-15", "11-30"], "automne", "#automne #feuilles"),
    "espace-bis": ("ESPACE", "sur l'espace", "🚀", ["espace"], None, "space", "#espace #planetes"),
    "contes-bis": ("IMAGINAIRE", "de contes et de magie", "🧙", ["contes", "sorciers", "fees-et-lutins", "dragons", "monstres", "nuit-et-reves", "chevaliers"], None, "fairy tale", "#contes #magie"),
    "aventure": ("AVENTURE", "pour partir à l'aventure", "🧭", ["explorateurs", "pirates", "far-west", "detectives", "agents-secrets", "super-heros"], None, "adventure", "#aventure #pirate"),
    "histoire": ("HISTOIRE", "pour voyager dans le temps", "🏺", ["antiquite", "egypte", "gaulois", "vikings", "prehistoire", "dinosaures", "mythologie"], None, "epic", "#histoire #antiquite"),
    "monde-bis": ("TOUR DU MONDE", "du monde entier", "🌏", ["tour-du-monde", "asie", "amerique-latine", "europe", "nouvel-an-chinois"], None, "voyage", "#tourdumonde #voyage"),
    "spectacle": ("SPECTACLE", "pour le spectacle et la musique", "🎪", ["spectacle", "cirque", "fete-de-la-musique", "cinema", "mode-et-defile", "bande-dessinee"], None, "circus", "#cirque #musique"),
    "sciences": ("SCIENCES", "pour petits inventeurs", "🔬", ["savants-fous", "inventeurs", "robots", "meteo", "volcans-et-tresors-de-la-terre"], None, "science", "#sciences #experience"),
    "ville": ("LA VILLE", "sur les métiers et les véhicules", "🚒", ["transports", "metiers", "pompiers-et-secours", "mon-quartier"], None, "city", "#metiers #vehicules"),
    "cuisine": ("DÎNETTE", "pour jouer à la marchande", "🧁", ["petits-chefs", "au-marche"], None, "cooking", "#dinette #cuisine"),
    "emotions": ("VIVRE ENSEMBLE", "sur les émotions et l'amitié", "💛", ["emotions", "amitie", "differences", "cinq-sens", "droits-de-l-enfant"], None, "happy", "#emotions #amitie"),
    "jeux-maison": ("JEUX MAISON", "de jeux à fabriquer", "🎯", ["fete-foraine", "jeux-olympiques"], None, "game", "#jeux #faitmaison"),
    "peinture": ("ARTS", "de peinture et d'arts plastiques", "🎨", ["artistes", "couleurs", "ecologie-et-recyclage"], None, "art", "#art #peinture"),
    "mercredi": ("MERCREDI", "pour le mercredi", "✂️", [], None, "happy", "#mercredi #ideeactivite"),
}
# Bricolages mal placés par leur thème
DEPLACES = {"horloge-assiette": "mercredi"}
FETES = list(GROUPES)[:5]
TITRES = ["{n} nouveaux bricolages {t}", "{n} autres nouveaux bricolages {t}", "Encore {n} idées de bricolages {t}", "{n} bricolages {t} à tester", "{n} bricolages {t} pour ton groupe"]


def police(nom, taille, graisse=800):
    if nom == "titre":
        return ImageFont.truetype(str(ICI / "polices/Fraunces_900Black.ttf"), taille)
    f = ImageFont.truetype(str(DEPOT / "publication/miniature/Nunito.ttf"), taille)
    f.set_variation_by_axes([graisse])
    return f


def lignes(texte, f, largeur):
    res, cours = [], ""
    for mot in texte.split():
        essai = f"{cours} {mot}".strip()
        if cours and f.getlength(essai) > largeur:
            res.append(cours)
            cours = mot
        else:
            cours = essai
    return res + [cours]


def logo(img, x, y, h):
    l = Image.open(SITE / "public/brand/logo-anim-en-poche.png").convert("RGBA")
    l = l.resize((round(l.width * h / l.height), h), Image.LANCZOS)
    img.paste(l, (x, y), l)


def arrondi(im, r):
    m = Image.new("L", (im.width * 2, im.height * 2), 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, m.width - 1, m.height - 1], r * 2, fill=255)
    return m.resize(im.size, Image.LANCZOS)


def couverture(titre, photos):
    img = Image.new("RGB", (L, H), FOND)
    d = ImageDraw.Draw(img)
    taille = 96
    while True:
        f = police("titre", taille)
        ls = lignes(titre, f, 770)
        if len(ls) <= 4:
            break
        taille -= 4
    y = 275
    for l in ls:
        d.text((80, y), l, font=f, fill=ENCRE)
        y += round(taille * 1.02)
    y = max(y + 22, 480)
    f = police("texte", 38)
    for l in ["à faire en centre de loisirs, en périscolaire", "ou à la maison"]:
        d.text((80, y), l, font=f, fill=BLEU)
        y += 50
    y = max(y + 28, 700)
    for i, p in enumerate(photos[:4]):
        im = ImageOps.fit(Image.open(p).convert("RGB"), (350, 350), Image.LANCZOS, centering=(0.5, 0.45))
        img.paste(im, (178 + (i % 2) * 374, y + (i // 2) * 374), arrondi(im, 34))
    y += 760
    f = police("texte", 40, 900)
    d.rounded_rectangle([178, y, 780, y + 68], 34, fill=BRIQUE)
    d.text((479, y + 34), "Glisse pour voir les étapes  »", font=f, fill="white", anchor="mm")
    logo(img, 880, 260, 130)
    return img


def diapo(b, etiquette, i, n):
    img = Image.new("RGB", (L, H), FOND)
    d = ImageDraw.Draw(img)
    materiel = ", ".join(m[:1].lower() + m[1:] for m in b["m"]).rstrip(".") + "."
    # Taille du texte réduite seulement si la fiche est longue, pour finir au-dessus des boutons de TikTok
    for corps in (30, 28, 26, 24):
        ft, fa, fm, fc = police("titre", 64 if corps > 26 else 56), police("texte", 33), police("texte", corps, 700), police("texte", corps, 900)
        pas = round(corps * 1.3)
        titre = lignes(b["t"], ft, 820)
        mat = lignes("Matériel : " + materiel, fm, 830)
        etapes = [lignes(e, fm, 765) for e in b["e"]]
        haut = len(titre) * (ft.size + 6) + 56 + len(mat) * pas + 24 + sum(len(e) * pas + 16 for e in etapes)
        photo = min(1000, 1640 - 45 - haut)
        if photo >= 760:
            break
    photo = max(photo, 700)
    im = ImageOps.fit(Image.open(b["photo"]).convert("RGB"), (L, photo), Image.LANCZOS, centering=(0.5, 0.55))
    img.paste(im, (0, 0))
    f = police("texte", 30, 900)
    txt = f"{etiquette} · {i}/{n}"
    w = f.getlength(txt) + 46
    d.rounded_rectangle([80, 276, 80 + w, 332], 28, fill=BRIQUE)
    d.text((80 + w / 2, 304), txt, font=f, fill="white", anchor="mm")
    logo(img, 930, 260, 110)
    y = photo + 40
    for l in titre:
        d.text((80, y), l, font=ft, fill=ENCRE)
        y += ft.size + 6
    d.text((80, y + 6), f"{b['a']} · {b['d']}", font=fa, fill=BLEU)
    y += 60
    for k, l in enumerate(mat):
        x = 80
        if k == 0:
            d.text((x, y), "Matériel : ", font=fc, fill=BRIQUE)
            x += fc.getlength("Matériel : ")
            l = l[len("Matériel : "):]
        d.text((x, y), l, font=fm, fill=ENCRE)
        y += pas
    y += 24
    for k, e in enumerate(etapes, 1):
        d.ellipse([80, y - 3, 124, y + 41], fill=OCRE)
        d.text((102, y + 19), str(k), font=police("texte", 27, 900), fill=ENCRE, anchor="mm")
        for l in e:
            d.text((144, y), l, font=fm, fill=ENCRE)
            y += pas
        y += 16
    return img, y


def sans_article(t):
    t = re.sub(r"^(Les|Le|La|Un|Une|Des)\s+|^L['’]", "", t)
    return t[:1].upper() + t[1:] if t else t


def fabriquer(job):
    nom, groupe, numero, total, ordre, fiches = job
    etiquette, suite, emoji, _, periode, son, tags = GROUPES[groupe]
    n = len(fiches)
    titre = TITRES[min(numero - 1, 4)].format(n=n, t=suite)
    dossier = CARROUSELS / nom
    dossier.mkdir(parents=True)
    couverture(titre, [b["photo"] for b in fiches]).save(dossier / "01-couverture.jpg", quality=86)
    bas = 0
    for i, b in enumerate(fiches, 1):
        img, y = diapo(b, etiquette, i, n)
        bas = max(bas, y)
        img.save(dossier / f"{i + 1:02d}-{b['s']}.jpg", quality=86)
    (dossier / f"{n + 2:02d}-fin.jpg").write_bytes((CARROUSELS / "egypte-1/10-fin.jpg").read_bytes())
    idees = ", ".join([sans_article(b["t"]) if i == 0 else sans_article(b["t"])[:1].lower() + sans_article(b["t"])[1:] for i, b in enumerate(fiches[:4])])
    (dossier / "infos.json").write_text(json.dumps({
        "titre": f"{titre} {emoji}",
        "description": f"{titre} {emoji} {idees}… Matériel et étapes sur chaque photo. Enregistre-le pour ton prochain mercredi 📌 "
                       f"Toutes les fiches gratuites sur animenpoche.fr\n{tags} #centredeloisirs #animateur #activitesenfants #bricolageenfant #ACM #periscolaire",
        "son": son, "theme": groupe, "numero": numero, "total": total, "periode": periode, "ordre": ordre}, ensure_ascii=False, indent=2) + "\n")
    return nom, n, bas


def main():
    deja = {f.stem[3:] for f in CARROUSELS.glob("*/[0-9]*.jpg")}
    fiches = []
    for f in sorted((SITE / "data/bricolages").glob("27-lot-*.json")):
        for b in json.loads(f.read_text()):
            b["photo"] = str(Path.home() / b["img"])
            if b["s"] not in deja:
                fiches.append(b)
    par = defaultdict(list)
    groupe_de = {t: g for g, v in GROUPES.items() for t in v[3]}
    for b in fiches:
        gs = [groupe_de[t] for t in b["th"] if t in groupe_de]
        if not gs:
            sys.exit(f"{b['s']} : aucun groupe pour {b['th']}")
        par[DEPLACES.get(b["s"]) or next((g for g in gs if g in FETES), gs[0])].append(b)
    # Un reste trop petit pour faire un carrousel va compléter un autre thème de la fiche, s'il en manque là-bas
    for g in list(GROUPES):
        r = len(par[g]) % 8
        if 0 < r < MINI and g not in FETES:
            for b in par[g][-r:]:
                for h in (groupe_de[t] for t in b["th"] if t in groupe_de):
                    if h != g and h not in FETES and len(par[h]) % 8:
                        par[g].remove(b)
                        par[h].append(b)
                        break
    jobs, restes = [], []
    for ordre, g in enumerate(GROUPES):
        b = par[g]
        k, r = divmod(len(b), 8)
        if r >= MINI:
            k += 1
        # paquets de 8 au plus ; le reste trop petit attend le prochain lot de fiches
        paquets = [b[i * 8:(i + 1) * 8] for i in range(k)]
        # Les restes sans saison forment la série « pour le mercredi » (dernier groupe, traité en fin de boucle)
        if g != "mercredi" and not GROUPES[g][4]:
            par["mercredi"] += b[k * 8:]
        else:
            restes += b[k * 8:]
        faits = [json.loads((d / "infos.json").read_text())["numero"] for d in CARROUSELS.glob(f"{g}-[0-9]*")]
        base = max(faits, default=0)
        jobs += [(f"{g}-{base + i}", g, base + i, base + k, ordre, p) for i, p in enumerate(paquets, 1)]
    print(len(fiches), "bricolages,", len(jobs), "carrousels,", len(restes), "en attente")
    for j in jobs:
        print(" ", j[0], len(j[5]), [b["s"] for b in j[5]][:4])
    if "--essai" in sys.argv:
        return
    with ProcessPoolExecutor(4) as e:
        for nom, n, bas in e.map(fabriquer, jobs):
            if bas > 1700:
                print("TEXTE TROP BAS", nom, bas)


if __name__ == "__main__":
    main()
