"""Refait publication/fiches.json : pour chaque vidéo (publiée ou à venir), l'adresse de sa fiche et les
données de la fiche (famille, résumé, âge, joueurs, matériel, durée).

À lancer depuis un ordinateur, pas depuis GitHub Actions : Cloudflare refuse les robots de GitHub,
le script de publication ne peut donc pas lire le site lui-même.
    python publication/fiches_maj.py
Puis enregistrer et envoyer fiches.json sur GitHub.
"""
import json
from concurrent.futures import ThreadPoolExecutor

import publier
from textes import infos_fiche


def main():
    titres = {v["titre"] for v in publier.catalogue().values()}
    titres |= {e["titre"] for e in publier.lire_registre()["publiees"].values()}
    if not publier._fiches_du_plan():
        raise SystemExit("Le plan du site n'a pas pu être lu : fiches.json n'est pas modifié.")
    def un(titre):
        lien = publier.lien_fiche(titre, direct=True)
        if lien == publier.CONFIG["lien_site"]:
            return titre, {"lien": lien}
        return titre, {"lien": lien, "info": infos_fiche(lien, publier.CONFIG["familles"])}
    with ThreadPoolExecutor(8) as ex:
        res = dict(sorted(ex.map(un, sorted(titres))))
    (publier.ICI / "fiches.json").write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n")
    sans = [t for t, v in res.items() if "info" not in v]
    print(f"{len(res)} vidéos, {len(res) - len(sans)} avec fiche ; sans fiche : {', '.join(sans) or 'aucune'}")


if __name__ == "__main__":
    main()
