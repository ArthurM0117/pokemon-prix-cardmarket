"""Codes imprimés sur les cartes (« PBL FR 114/084 », depuis Écarlate et Violet) → identifiants TCGdex.

    python scripts/catalogue/codes.py <dossier de sortie>
"""

import json
import pathlib
import sys
from concurrent.futures import ThreadPoolExecutor

from commun import TCGDEX, ecrire, exiger


def main(sortie):
    extensions = [s['id'] for s in exiger(f'{TCGDEX}/fr/sets')]
    with ThreadPoolExecutor(8) as pool:
        fiches = list(pool.map(lambda i: exiger(f'{TCGDEX}/fr/sets/{i}'), extensions))
    codes = {}
    for fiche in fiches:
        abreviation = fiche.get('abbreviation') or {}
        for code in {abreviation.get('official'), abreviation.get('localized')} - {None, ''}:
            codes.setdefault(code.upper(), []).append(fiche['id'])
    ecrire(sortie / 'set_codes.json', json.dumps(dict(sorted(codes.items())), ensure_ascii=False, indent=1))
    print(f'{len(fiches)} extensions, {len(codes)} codes')


if __name__ == '__main__':
    main(pathlib.Path(sys.argv[1]))
