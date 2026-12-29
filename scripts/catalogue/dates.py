"""Dates de sortie des extensions ({id: "AAAA-MM-JJ"}), d'après TCGdex.

    python scripts/catalogue/dates.py <dossier de sortie>
"""

import json
import pathlib
import sys
from concurrent.futures import ThreadPoolExecutor

from commun import TCGDEX, ecrire, exiger


def main(sortie):
    # Le français d'abord ; l'anglais pour les extensions qu'il n'a pas.
    extensions = {}
    for langue in ('fr', 'en'):
        for s in exiger(f'{TCGDEX}/{langue}/sets'):
            extensions.setdefault(s['id'], langue)
    with ThreadPoolExecutor(6) as pool:
        dates = dict(pool.map(
            lambda e: (e[0], exiger(f'{TCGDEX}/{e[1]}/sets/{e[0]}').get('releaseDate')), sorted(extensions.items())
        ))
    connues = {i: d for i, d in dates.items() if d}
    ecrire(sortie / 'release_dates.json', json.dumps(connues, ensure_ascii=False, indent=0))
    print(f"{len(connues)} dates ; sans date : {', '.join(i for i, d in dates.items() if not d) or 'aucune'}")


if __name__ == '__main__':
    main(pathlib.Path(sys.argv[1]))
