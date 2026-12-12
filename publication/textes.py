"""Titres, descriptions et hashtags adaptés à chaque réseau.

Tout part de la fiche du jeu sur animenpoche.fr (données structurées de la page) :
- la famille du jeu, lue dans l'adresse de la fiche ;
- le résumé de la règle ;
- l'âge, le nombre de joueurs, le matériel et la durée (questions de la FAQ).

Principes suivis, réseau par réseau :
- les moteurs de recherche des réseaux lisent le texte : les mots que tape un animateur
  (« jeu de ballon », « 6-8 ans », « sans matériel », « centre de loisirs ») vont en tête ;
- YouTube : titre riche en mots-clés, résumé dans les 2 premières lignes, 3 hashtags (affichés
  au-dessus du titre) et des tags ;
- TikTok et Instagram : une accroche courte en première ligne, peu de hashtags mais précis,
  l'adresse du site en clair (les liens n'y sont pas cliquables) ;
- Facebook : ton de conversation, lien cliquable, 2 ou 3 hashtags ;
- Pinterest : titre et description descriptifs (c'est un moteur de recherche visuel), pas de hashtags.
"""
import html
import json
import re

import requests

SITE = "https://animenpoche.fr"

# Hashtags propres à chaque famille (en plus des hashtags communs)
TAGS_FAMILLE = {
    "jeux-de-ballon": ["jeuxdeballon", "jeuxsportifs"],
    "jeux-de-poursuite": ["jeuxdecour", "jeuxdepoursuite"],
    "jeux-de-relais": ["jeuxderelais", "jeuxsportifs"],
    "corde-a-sauter": ["cordeasauter", "jeuxdecour"],
    "jeux-d-adresse": ["jeuxdadresse"],
    "jeux-dynamiques": ["jeuxdynamiques", "jeuxdecour"],
    "jeux-de-contact": ["jeuxdecontact"],
    "jeux-de-confiance": ["jeuxdeconfiance", "cohesiondegroupe"],
    "jeux-d-expression": ["jeuxdexpression", "theatre"],
    "jeux-calmes": ["jeuxcalmes", "tempscalme"],
    "relaxation": ["relaxationenfant", "tempscalme"],
    "jeux-de-connaissance": ["briseglace", "jeuxdeconnaissance"],
    "jeux-d-attention": ["jeuxdattention", "concentration"],
    "jeux-d-ecoute": ["jeuxdecoute", "concentration"],
    "jeux-du-toucher": ["jeuxsensoriels"],
    "jeux-de-memoire": ["jeuxdememoire"],
    "jeux-cooperatifs": ["jeuxcooperatifs", "cooperation"],
    "jeux-du-monde": ["jeuxdumonde"],
    "jeux-de-nature": ["jeuxdehors", "nature"],
    "jeux-d-approche": ["jeuxdapproche", "grandjeu"],
    "jeux-d-observation": ["jeuxdobservation"],
    "jeux-de-des": ["jeuxdedes"],
    "jeux-chantes": ["jeuxchantes", "comptines"],
    "jeux-de-langage": ["jeuxdemots"],
    "jeux-de-cartes": ["jeuxdecartes"],
    "jeux-de-billes": ["billes"],
    "grands-jeux": ["grandjeu", "colo"],
    "jeux-de-lutte": ["jeuxdelutte", "jeuxdopposition"],
}
COMMUNS = ["animateur", "centredeloisirs", "jeuxenfants", "BAFA", "periscolaire", "colo", "ACM"]


def _phrase(t):
    """Première phrase d'un texte, sans le point final."""
    t = (t or "").strip()
    return re.split(r"(?<=[.!?])\s", t, maxsplit=1)[0].rstrip(".").strip()


def infos_fiche(lien, familles):
    """Lit la fiche du jeu. Renvoie un dict (vide si la page est absente ou n'est pas une fiche)."""
    morceaux = lien.split("/jeux/")
    if len(morceaux) != 2 or "/" not in morceaux[1]:
        return {}
    slug_famille = morceaux[1].split("/")[0]
    info = {"slug_famille": slug_famille, "famille": familles.get(slug_famille, "")}
    try:
        page = requests.get(lien, timeout=60).text
    except requests.RequestException:
        return info
    for bloc in re.findall(r'<script type="application/ld\+json">(.*?)</script>', page, re.S):
        try:
            d = json.loads(bloc)
        except ValueError:
            continue
        objets = d.get("@graph", [d]) if isinstance(d, dict) else []
        for o in objets:
            if o.get("@type") == "LearningResource" and o.get("description"):
                info["resume"] = o["description"].strip()
            if o.get("@type") == "FAQPage":
                for q in o.get("mainEntity", []):
                    nom = q.get("name", "").lower()
                    rep = q.get("acceptedAnswer", {}).get("text", "")
                    if "âge" in nom:
                        info["age"] = _phrase(rep)
                    elif "joueurs" in nom:
                        info["joueurs"] = _phrase(rep)
                    elif "matériel" in nom:
                        info["materiel"] = _phrase(rep)
                    elif "temps" in nom or "dure" in nom:
                        info["duree"] = _phrase(rep)
    m = re.search(r'<meta name="description" content="([^"]+)"', page)
    if m:
        # « Jeu d'expression tous âges, en intérieur, sans matériel. » : le profil du jeu en une ligne
        info["profil"] = _phrase(html.unescape(m.group(1)))
    return info


def _singulier(famille):
    """« Jeux de ballon » → « jeu de ballon » ; « Relaxation » → « relaxation »."""
    f = famille[:1].lower() + famille[1:]
    f = f.replace("grands jeux", "grand jeu")
    # « jeux calmes » → « jeu calme », « jeux coopératifs » → « jeu coopératif » (adjectif au singulier)
    f = re.sub(r"^jeux ((?!de\b|du\b|d')\w+?)s\b", r"jeu \1", f)
    f = re.sub(r"^jeux\b", "jeu", f)
    # « relaxation », « corde à sauter » → « jeu de relaxation », « jeu de corde à sauter »
    return f if f.startswith(("jeu", "grand jeu")) else f"jeu de {f}"


def _age_court(age):
    """« Dès 6 ans » / « 6-12 ans » / « Tous âges » → morceau de titre, ou vide."""
    if not age:
        return ""
    a = age.strip()
    if re.search(r"tous", a, re.I):
        return "tous âges"
    m = re.search(r"(\d+)\s*(?:-|à)\s*(\d+)\s*ans", a)
    if m:
        return f"{m.group(1)}-{m.group(2)} ans"
    m = re.search(r"(\d+)\s*ans", a)
    return f"dès {m.group(1)} ans" if m else ""


def _sans_materiel(info):
    return bool(re.search(r"aucun matériel|sans matériel", (info.get("materiel", "") + " " + info.get("profil", "")), re.I))


# Hashtag large (analyse du 13/12 : les mots du métier ont peu de vues, #jeu et #challenge en ont beaucoup)
CHALLENGE = {"jeux-de-ballon", "jeux-de-relais", "corde-a-sauter", "jeux-d-adresse", "jeux-dynamiques",
             "jeux-de-lutte", "jeux-de-poursuite"}


def _large(info):
    return "challenge" if info.get("slug_famille") in CHALLENGE else "jeu"


def _hashtags(info, n, extra=()):
    tags = list(extra) + TAGS_FAMILLE.get(info.get("slug_famille"), []) + COMMUNS
    if _sans_materiel(info):
        tags.insert(len(extra), "sansmateriel")
    vus, out = set(), []
    for t in tags:
        if t.lower() not in vus:
            vus.add(t.lower())
            out.append("#" + t)
    return " ".join(out[:n])


def _couper(texte, n):
    if len(texte) <= n:
        return texte
    return texte[: n - 1].rsplit(" ", 1)[0].rstrip(" ,;:") + "…"


def textes(titre, lien, config, info=None):
    """Les textes de chaque réseau pour un jeu. Les clés sont les noms de plateformes de config.json.
    info : données de la fiche déjà connues (fiches.json) ; sinon la fiche est lue sur le site."""
    if info is None:
        info = infos_fiche(lien, config.get("familles", {}))
    fam = _singulier(info["famille"]) if info.get("famille") else "jeu"
    age = _age_court(info.get("age"))
    resume = info.get("resume", "")
    sans_mat = _sans_materiel(info)

    # Points pratiques, dans l'ordre où un animateur les cherche
    points = [p for p in (
        f"👶 Âge : {info['age']}" if info.get("age") else "",
        f"👥 Joueurs : {info['joueurs']}" if info.get("joueurs") else "",
        f"🎒 Matériel : {info['materiel']}" if info.get("materiel") else "",
        f"⏱️ Durée : {info['duree']}" if info.get("duree") else "",
    ) if p]

    # Mots-clés d'en-tête : « jeu d'expression pour enfants, tous âges, sans matériel »
    cles = ", ".join(x for x in (f"{fam} pour enfants", age, "sans matériel" if sans_mat else "") if x)

    # Accroche courte (TikTok, Instagram) : une question qui parle au besoin de l'animateur
    if sans_mat:
        accroche = f"Un {fam} sans matériel, prêt en 30 secondes 👇"
    elif age.startswith("dès "):
        accroche = f"Un {fam} pour les enfants à partir de {age[4:]} 👇"
    elif age and age != "tous âges":
        accroche = f"Un {fam} pour les {age} 👇"
    else:
        accroche = f"Un {fam} à tester avec ton groupe 👇"
    if not info.get("famille"):
        accroche = "Un jeu à tester avec ton groupe 👇"

    # ---------- YouTube (vidéo longue) ----------
    t_yt = f"{titre} : {fam} pour enfants" + (f" ({age})" if age else "") + ", règles en 1 minute"
    if len(t_yt) > 100:
        t_yt = f"{titre} : {fam} pour enfants, règles en 1 minute"
    if len(t_yt) > 100:
        t_yt = _couper(titre, 100)
    d_yt = "\n".join(x for x in (
        f"{titre} : {cles}. La règle du jeu en vidéo, prête à animer en accueil de loisirs, en périscolaire, à l'école ou en colo.",
        "",
        resume,
        "",
        "\n".join(points),
        "",
        f"📄 Fiche complète gratuite, avec variantes et conseils d'animateur : {lien}",
        "",
        config["pied"],
        "",
        " ".join(["#" + t for t in TAGS_FAMILLE.get(info.get("slug_famille"), ["jeuxenfants"])[:1]] + ["#" + _large(info), "#animateur"]),
    ) if x is not None)
    d_yt = re.sub(r"\n{3,}", "\n\n", d_yt).strip()
    tags_yt = [t for t in (titre, f"{fam} pour enfants", f"{fam}", "jeu pour enfants", "jeux centre de loisirs",
                            "animation enfants", "BAFA", "jeux colo", "jeux périscolaire",
                            "jeu sans matériel" if sans_mat else "", f"jeu {age}" if age else "") if t]

    # ---------- YouTube Short ----------
    t_sh = _couper(f"{titre} : {fam} pour enfants" + (f" ({age})" if age else ""), 90) + " #Shorts"
    d_sh = "\n".join((
        f"{titre} : {cles}. La règle en 1 minute.",
        f"📄 Fiche gratuite : {lien}",
        "",
        _hashtags(info, 5, extra=["Shorts", _large(info), (TAGS_FAMILLE.get(info.get("slug_famille")) or ["jeuxenfants"])[0], "animateur"]),
    ))

    # ---------- TikTok (légende à coller ; le texte sert à la recherche TikTok) ----------
    d_tt = "\n".join(x for x in (
        accroche,
        f"« {titre} » : {cles}.",
        _couper(resume, 220) if resume else "",
        "📌 Enregistre-la pour ta prochaine animation !",
        "Fiche complète gratuite sur animenpoche.fr (lien en bio)",
        # Hashtags les plus portés par les vidéos mises en avant du créneau (relevé TikTok du 13/12, 363 vidéos)
        _hashtags(info, 6, extra=[_large(info), "animateur", "bafa", "animation",
                                  (TAGS_FAMILLE.get(info.get("slug_famille")) or ["jeuxenfants"])[0], "centredeloisirs"]),
    ) if x)

    # ---------- Instagram (Reel) ----------
    d_ig = "\n".join(x for x in (
        accroche,
        "",
        f"« {titre} » : {cles}.",
        _couper(resume, 300) if resume else "",
        "",
        "\n".join(points[:3]),
        "",
        "📌 Enregistre ce Reel pour ta prochaine animation et envoie-le à ton équipe d'anims !",
        "📄 Fiche complète gratuite : lien en bio (animenpoche.fr)",
        "",
        _hashtags(info, 8, extra=[_large(info)]),
    ) if x is not None)
    d_ig = re.sub(r"\n{3,}", "\n\n", d_ig).strip()

    # ---------- Facebook ----------
    d_fb = "\n".join(x for x in (
        f"Vous cherchez un {fam} pour votre groupe ? Voici « {titre} »" + (f", pour les {age}" if age and age != "tous âges" else "") + ".",
        _couper(resume, 400) if resume else "",
        "",
        "\n".join(points),
        "",
        f"📄 La fiche complète, gratuite, avec variantes et conseils : {lien}",
        "Et vous, vous y jouez comment ? Dites-le en commentaire 👇",
        "",
        _hashtags(info, 3),
    ) if x is not None)
    d_fb = re.sub(r"\n{3,}", "\n\n", d_fb).strip()
    t_fb = _couper(f"{titre} : {fam} pour enfants", 100)

    # ---------- Pinterest (moteur de recherche visuel : phrases descriptives, pas de hashtags) ----------
    t_pin = _couper(f"{titre} : {fam} pour enfants" + (f" ({age})" if age else "") + ", règle du jeu", 100)
    d_pin = _couper(" ".join(x for x in (
        f"{titre}, {cles} : la règle du jeu expliquée en vidéo.",
        resume,
        "Idéal en accueil de loisirs, en périscolaire, à l'école ou en colo.",
        "Fiche gratuite avec variantes sur Anim' en poche.",
    ) if x), 500)

    return {
        "youtube": {"titre": t_yt, "description": d_yt, "tags": tags_yt},
        "youtube_short": {"titre": t_sh, "description": d_sh, "tags": tags_yt},
        "tiktok": {"titre": titre, "description": d_tt},
        "instagram": {"titre": titre, "description": d_ig},
        "facebook": {"titre": t_fb, "description": d_fb},
        "pinterest": {"titre": t_pin, "description": d_pin},
    }

