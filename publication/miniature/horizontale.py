# -*- coding: utf-8 -*-
"""Version horizontale (YouTube classique) d'une vidéo tournée en vertical, et sa miniature 1280x720.

- video_169 : la vidéo verticale centrée sur un fond 1920x1080 fait de la même vidéo, agrandie et floutée
  (+ 1 s d'image de fin facultative, comme sur la verticale). Rien n'est refait : seul ffmpeg travaille.
- miniature_169 : la scène illustrée du jeu (Gemini, 9:16) recadrée en 16:9 : fond flouté de la scène,
  les personnages nets à droite, le nom du jeu en gros à gauche, même style que les miniatures verticales.

Usage : python horizontale.py video vertical.mp4 sortie.mp4 [image_fin.jpg]
        python horizontale.py miniature scene.png "Le Snake" sortie.jpg
"""
import json
import re
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ICI = Path(__file__).resolve().parent
NUNITO = ICI / "Nunito.ttf"
JAUNE, BLANC, MARINE, ORANGE = (255, 214, 10), (255, 255, 255), (19, 22, 73), (255, 112, 31)
L, H = 1280, 720

# fond : réduit, flouté puis agrandi (bien plus rapide qu'un flou en pleine taille), un peu assombri
FOND = ("scale=480:270:force_original_aspect_ratio=increase,crop=480:270,boxblur=12:3,"
        "scale=1920:1080,eq=brightness=-0.10:saturation=1.15")


def _flux(video):
    info = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,r_frame_rate,sample_rate",
         "-of", "json", str(video)], check=True, capture_output=True, text=True).stdout
    flux = json.loads(info)["streams"]
    return next(x for x in flux if x["codec_type"] == "video"), next((x for x in flux if x["codec_type"] == "audio"), None)


def video_169(vertical, dest, image_fin=None, secondes_fin=1):
    v, a = _flux(vertical)
    fps = v["r_frame_rate"]
    filtre = (f"[0:v]setsar=1,split[a][b];[a]{FOND}[fond];[b]scale=-2:1080[av];"
              f"[fond][av]overlay=(W-w)/2:0,fps={fps},format=yuv420p,setsar=1[deb]")
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(vertical)]
    if image_fin:
        cmd += ["-loop", "1", "-t", str(secondes_fin), "-i", str(image_fin)]
        filtre += (f";[1:v]scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,"
                   f"setsar=1,fps={fps},format=yuv420p[fin]")
        if a:
            sr = a.get("sample_rate", "44100")
            cmd += ["-f", "lavfi", "-t", str(secondes_fin), "-i", f"anullsrc=channel_layout=stereo:sample_rate={sr}"]
            filtre += (f";[0:a]aformat=sample_rates={sr}:channel_layouts=stereo[a0];"
                       "[deb][a0][fin][2:a]concat=n=2:v=1:a=1[v][son]")
            cmd += ["-filter_complex", filtre, "-map", "[v]", "-map", "[son]"]
        else:
            cmd += ["-filter_complex", filtre + ";[deb][fin]concat=n=2:v=1:a=0[v]", "-map", "[v]"]
    else:
        cmd += ["-filter_complex", filtre, "-map", "[deb]"] + (["-map", "0:a"] if a else [])
    if a:
        cmd += ["-c:a", "aac", "-b:a", "160k"]
    cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-movflags", "+faststart", str(dest)]
    subprocess.run(cmd, check=True)
    return dest


# ---------- miniature 1280x720 ----------

def _police(t):
    f = ImageFont.truetype(str(NUNITO), t)
    f.set_variation_by_axes([1000])  # Black
    return f


def _couper(titre):
    mots = []
    for m in titre.split():  # « ! », « ? », « … » restent collés au mot d'avant
        if mots and not any(c.isalnum() for c in m):
            mots[-1] += "\u00a0" + m
        else:
            mots.append(m)
    if len(mots) == 1 and "-" in mots[0] and len(titre) > 12:  # PERSONNAGES-MYSTÈRE → 2 lignes
        i = mots[0].index("-") + 1
        return [mots[0][:i], mots[0][i:]]
    if len(mots) == 1 or len(titre) <= 12:
        return [" ".join(mots)]
    if len(mots) >= 4 and len(titre) > 22:  # titres longs : 3 lignes
        best = None
        for i in range(1, len(mots) - 1):
            for j in range(i + 1, len(mots)):
                ls = [" ".join(mots[:i]), " ".join(mots[i:j]), " ".join(mots[j:])]
                e = max(map(len, ls))
                if best is None or e < best[0]:
                    best = (e, ls)
        return best[1]
    best = None
    for i in range(1, len(mots)):
        a, b = " ".join(mots[:i]), " ".join(mots[i:])
        e = abs(len(a) - len(b))
        if best is None or e < best[0]:
            best = (e, [a, b])
    return best[1]


def _cover(img, w, h, cx=0.5, cy=0.5):
    r = max(w / img.width, h / img.height)
    img = img.resize((round(img.width * r), round(img.height * r)), Image.LANCZOS)
    x = min(max(0, round(img.width * cx - w / 2)), img.width - w)
    y = min(max(0, round(img.height * cy - h / 2)), img.height - h)
    return img.crop((x, y, x + w, y + h))


def _titre(lignes, largeur_max, hauteur_max):
    taille = 150
    while taille > 50:
        f = _police(taille)
        c = max(8, taille // 7)
        larg = max(f.getbbox(l)[2] - f.getbbox(l)[0] for l in lignes) + 2 * c
        if larg <= largeur_max and int(taille * 1.02) * len(lignes) + 2 * c <= hauteur_max:
            break
        taille -= 4
    f, c, hl = _police(taille), max(8, taille // 7), int(taille * 1.02)
    calque = Image.new("RGBA", (largeur_max + 40, hl * len(lignes) + 2 * c + 30), (0, 0, 0, 0))
    ombre = Image.new("RGBA", calque.size, (0, 0, 0, 0))
    d, do = ImageDraw.Draw(calque), ImageDraw.Draw(ombre)
    cx = calque.width // 2
    couleurs = [JAUNE, BLANC, JAUNE]
    for i, l in enumerate(lignes):
        y = c + i * hl
        do.text((cx + 7, y + 10), l, font=f, fill=(0, 0, 0, 160), anchor="ma", stroke_width=c, stroke_fill=(0, 0, 0, 160))
        d.text((cx, y), l, font=f, fill=couleurs[i], anchor="ma", stroke_width=c, stroke_fill=MARINE)
    return Image.alpha_composite(ombre.filter(ImageFilter.GaussianBlur(6)), calque)


def _pastille(texte, taille=38):
    f = _police(taille)
    w = f.getbbox(texte)[2] + 52
    p = Image.new("RGBA", (w + 12, taille * 2 + 4), (0, 0, 0, 0))
    d = ImageDraw.Draw(p)
    d.rounded_rectangle([6, 6, w + 6, taille * 2 - 2], radius=taille, fill=ORANGE, outline=BLANC, width=5)
    d.text(((w + 12) // 2, taille + 2), texte, font=f, fill=BLANC, anchor="mm")
    return p


def miniature_169(scene, titre, dest, cy=0.62):
    """scene : illustration 9:16 sans titre (scenes/<dossier>.png). cy : hauteur des personnages (0 = haut)."""
    src = Image.open(scene).convert("RGB")
    fond = _cover(src, L, H, cy=cy).filter(ImageFilter.GaussianBlur(14))
    fond = Image.blend(fond, Image.new("RGB", (L, H), MARINE), 0.35).convert("RGBA")
    # personnages nets à droite, bord gauche fondu
    lp = 640
    net = _cover(src, lp, H, cy=cy).convert("RGBA")
    masque = Image.new("L", (lp, H), 255)
    dm = ImageDraw.Draw(masque)
    for x in range(120):
        dm.line([(x, 0), (x, H)], fill=round(255 * x / 120))
    net.putalpha(masque)
    fond.alpha_composite(net, (L - lp, 0))
    # titre à gauche
    t = re.sub(r"\s*\([^)]*\)", "", titre).strip().upper()
    bloc = _titre(_couper(t), 700, 430).rotate(3, resample=Image.BICUBIC)
    p = _pastille("LA RÈGLE EN 1 MIN").rotate(3, resample=Image.BICUBIC, expand=True)
    total = bloc.height + p.height - 10
    y0 = (H - total) // 2
    x0 = 345 - bloc.width // 2
    fond.alpha_composite(bloc, (max(0, x0), y0))
    fond.alpha_composite(p, (max(0, 345 - p.width // 2), y0 + bloc.height - 10))
    fond.convert("RGB").save(dest, "JPEG", quality=90, optimize=True)  # < 2 Mo exigé par YouTube
    return dest


if __name__ == "__main__":
    if sys.argv[1] == "video":
        print(video_169(sys.argv[2], sys.argv[3], sys.argv[4] if len(sys.argv) > 4 else None))
    else:
        print(miniature_169(sys.argv[2], sys.argv[3], sys.argv[4]))
