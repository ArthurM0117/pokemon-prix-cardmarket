"""Images de secours, pour ce que TCGdex n'a dans aucune langue.

    python scripts/catalogue/images.py <dossier de sortie>     (après scans.py, dont il lit le résultat)

- Cartes : numéro de la photo TCGplayer (version anglaise), d'après la fiche TCGdex. Celles qui ont un scan français sur
  Poképédia n'en ont pas besoin.
- Logos d'extension : fichier français de Poképédia (logos.py), écrit « pokepedia:fichier ».
"""

import json
import pathlib
import sys
import time
import urllib.parse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

from commun import TCGDEX, ecrire, exiger, fichiers_pokepedia, lire_json, pokepedia
from logos import CONNUS, meilleur_logo

LANGUES = ['en', 'es', 'it', 'de', 'pt']


def main(sortie):
    scans = json.loads((sortie / 'pokepedia_fr.json').read_text(encoding='utf-8'))

    # 1. Extensions (hors TCG Pocket), en français et dans les langues de secours (toutes n'y sont pas).
    series = [s['id'] for s in exiger(f'{TCGDEX}/fr/series') if s['id'] != 'tcgp']
    with ThreadPoolExecutor(8) as ex:
        fiches = list(ex.map(lambda i: exiger(f'{TCGDEX}/fr/series/{i}'), series))
    extensions = {e['id']: (serie['name'], e['name']) for serie in fiches for e in serie['sets']}
    with ThreadPoolExecutor(12) as ex:
        par_langue = {
            langue: dict(zip(extensions, ex.map(
                lambda i, lire=lire, l=langue: lire(f'{TCGDEX}/{l}/sets/{i}') or {}, extensions
            )))
            for langue, lire in [('fr', exiger), *((l, lire_json) for l in LANGUES)]
        }

    # 2. Cartes sans image dans aucune langue → numéro TCGplayer de leur fiche.
    manquantes = []
    for sid in extensions:
        ailleurs = {
            c['localId'] for l in LANGUES for c in par_langue[l][sid].get('cards') or [] if c.get('image')
        }
        for c in par_langue['fr'][sid].get('cards') or []:
            if not c.get('image') and c['localId'] not in ailleurs and c['id'] not in scans:
                manquantes.append(c['id'])
    with ThreadPoolExecutor(12) as ex:
        details = dict(zip(manquantes, ex.map(
            lambda i: lire_json(f'{TCGDEX}/fr/cards/{urllib.parse.quote(i)}') or {}, manquantes
        )))
    cartes, sans_rien = {}, defaultdict(list)
    for cid, d in details.items():
        ids = [(v.get('thirdParty') or {}).get('tcgplayer') for v in d.get('variants_detailed') or []]
        # Extension toute neuve (versions « generated », sans numéros) : le numéro est aussi dans ses prix TCGplayer.
        prix = (d.get('pricing') or {}).get('tcgplayer') or {}
        ids += [p.get('productId') for p in prix.values() if isinstance(p, dict)]
        if numero := next((i for i in ids if i), None):
            cartes[cid] = numero
        else:
            sans_rien[(d.get('set') or {}).get('name', '?')].append(f'{cid} {d.get("name", "")}')

    # 3. Logos des extensions qui n'en ont chez TCGdex dans aucune langue : liste vérifiée, sinon recherche par le nom.
    sans_logo = [
        sid for sid in extensions if not any(par_langue[l][sid].get('logo') for l in ['fr', *LANGUES])
    ]
    disponibles = [f for f in fichiers_pokepedia('Logo_') if f.endswith('_JCC.png')]
    logos, trouves = {}, []
    for sid in sans_logo:
        serie, nom = extensions[sid]
        fichier = CONNUS.get(sid)
        if not fichier and (fichier := meilleur_logo(nom, serie, disponibles)):
            trouves.append(f'{sid} ({nom}) → {fichier}')
        if fichier:
            logos[sid] = f'pokepedia:{fichier}'
    # Fichier renommé ou effacé depuis : pas de logo cassé.
    existants = set()
    fichiers = sorted({f.split(':', 1)[1] for f in logos.values()})
    for debut in range(0, len(fichiers), 40):
        pages = pokepedia(
            action='query', prop='imageinfo', iiprop='size',
            titles='|'.join(f'Fichier:{f}' for f in fichiers[debut:debut + 40]),
        )['query']['pages'].values()
        existants |= {p['title'].split(':', 1)[1].replace(' ', '_') for p in pages if p.get('imageinfo')}
        time.sleep(0.5)
    logos = {sid: f for sid, f in logos.items() if f.split(':', 1)[1] in existants}

    ecrire(sortie / 'fallback_images.json', json.dumps(
        {'cards': dict(sorted(cartes.items())), 'logos': dict(sorted(logos.items()))}, ensure_ascii=False, indent=0
    ))
    print(f'{len(manquantes)} cartes sans image dans aucune langue : {len(cartes)} photos TCGplayer')
    for nom, items in sans_rien.items():
        print(f'  sans rien, {nom} : {", ".join(items)}')
    print(f'{len(logos)} logos, dont trouvés par le nom :')
    print('\n'.join(f'  {t}' for t in trouves) or '  aucun')
    print('Sans logo :', ', '.join(f'{sid} ({extensions[sid][1]})' for sid in sans_logo if sid not in logos))


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main(pathlib.Path(sys.argv[1]))
