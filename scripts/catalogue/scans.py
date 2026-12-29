"""Construit la table « carte TCGdex sans image FR → scan français Poképédia ».

Étapes : cartes FR sans image chez TCGdex ; liste des fichiers « Carte_… » de Poképédia ;
pour chaque extension, le préfixe Poképédia qui contient le plus de numéros manquants.

    python scripts/catalogue/scans.py <dossier de sortie>
"""
import json
import pathlib
import re
import sys
import time
import unicodedata
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

from commun import TCGDEX, ecrire, exiger, fichiers_pokepedia, pokepedia

sys.stdout.reconfigure(encoding='utf-8')
SORTIE = pathlib.Path(sys.argv[1])


def norm(s):
    s = unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode().lower()
    s = re.sub(r'(?<=[a-z])(?=\d)|(?<=\d)(?=[a-z])', ' ', s)  # « classique30e » → « classique 30 e »
    return re.sub(r'[^a-z0-9]+', ' ', s).strip()


def num(s):
    """Numéro comparable : « 001 » → « 1 », « TG01 » → « TG1 »."""
    m = re.fullmatch(r'([A-Za-z]*)0*(\d+)([A-Za-z]*)', s.strip())
    return f'{m[1].upper()}{m[2]}{m[3].upper()}' if m else s.strip().upper()


# 1. Cartes FR sans image chez TCGdex (hors TCG Pocket).
api = f'{TCGDEX}/fr'
series = [s['id'] for s in exiger(f'{api}/series') if s['id'] != 'tcgp']
with ThreadPoolExecutor(8) as ex:
    serie_details = list(ex.map(lambda i: exiger(f'{api}/series/{i}'), series))
sets = {st['id']: (sd['name'], st['name']) for sd in serie_details for st in sd['sets']}
with ThreadPoolExecutor(12) as ex:
    details = dict(zip(sets, ex.map(lambda i: exiger(f'{api}/sets/{i}'), sets)))
missing = defaultdict(list)  # setId -> [(cardId, localId)]
for sid, d in details.items():
    for c in d.get('cards', []):
        if not c.get('image'):
            missing[sid].append((c['id'], c['localId']))
total_missing = sum(len(v) for v in missing.values())
print(f'{total_missing} cartes FR sans image dans {len(missing)} extensions')

# 2. Fichiers « Carte_… » de Poképédia (liste paginée, avec pause entre les requêtes).
files = fichiers_pokepedia('Carte_')
print(f'{len(files)} fichiers « Carte_ » sur Poképédia')

by_prefix = defaultdict(dict)  # préfixe -> {numéro comparable: fichier}
pattern = re.compile(r'^Carte_(.+)_([A-Za-z]{0,4}\d{1,4}[A-Za-z]{0,2})\.(png|jpg|jpeg|webp)$', re.I)
for f in files:
    m = pattern.match(f)
    if m:
        by_prefix[m[1]].setdefault(num(m[2]), f)

# 3. Meilleur préfixe par extension : le plus de numéros manquants trouvés, nom proche de l'extension.
SUBSET_WORDS = ['galerie de dresseurs', 'galerie galaroise', 'coffre etincelant', 'collection classique']

# Noms trop différents d'un site à l'autre (abréviations, orthographes de TCGdex) : correspondance explicite.
# La vérification des noms de cartes s'applique aussi à ces extensions.
ALIASES = {
    'svp': 'Promo_SV',
    'mep': 'Promo_ME',
    'basep': 'Promo_Wizards',
    'dp4': 'Diamant_&_Perle_Duels_au_sommet',
    'tk-bw-e': 'Noir_&_Blanc_Kit_du_Dresseur_Minotaupe',
    'tk-bw-z': 'Noir_&_Blanc_Kit_du_Dresseur_Zoroark',
    'tk-sm-l': 'Soleil_et_Lune_Kit_du_Dresseur_Lougaroc',
    'tk-sm-r': "Soleil_et_Lune_Kit_du_Dresseur_Raichu_d'Alola",
    'tk-dp-l': 'Diamant_&_Perle_Kit_Dresseur_Lucario',
    'tk-dp-m': 'Diamant_&_Perle_Kit_Dresseur_Manaphy',
    'tk-ex-p': 'EX_Kit_Dresseur_2_Posipi',
    'tk-xy-p': 'XY_Kit_du_Dresseur_Pikachu_Catcheur',
}
mapping, report = {}, []
for sid, cards in sorted(missing.items()):
    serie_name, set_name = sets[sid]
    wanted = {num(l): cid for cid, l in cards}
    name = norm(set_name)
    for w in SUBSET_WORDS:
        name = name.replace(w, '').strip()
    stop = {'et', 'de', 'la', 'le', 'des', 'du'}
    tokens = set(name.split()) - stop
    full = set(norm(set_name).split()) - stop  # nom complet, sous-collection comprise
    best, best_score = None, None
    if sid in ALIASES and ALIASES[sid] in by_prefix:
        hits = sum(1 for n in wanted if n in by_prefix[ALIASES[sid]])
        best, best_score = ALIASES[sid], (hits, 1.0, 0)
    for prefix, nums in ({} if best else by_prefix).items():
        ptokens = set(norm(prefix).split())
        if not tokens or not tokens <= ptokens:
            continue  # le nom de l'extension doit figurer dans le préfixe
        hits = sum(1 for n in wanted if n in nums)
        if not hits:
            continue
        # Le plus de numéros trouvés ; à égalité, le nom le plus proche du nom complet
        # (« … Collection Classique » plutôt que l'extension principale), puis le plus court.
        overlap = len(full & ptokens) / len(full | ptokens)
        score = (hits, overlap, -len(prefix))
        if best_score is None or score > best_score:
            best, best_score = prefix, score
    best_hits = best_score[0] if best_score else 0
    if best and best_hits:
        for n, cid in wanted.items():
            if n in by_prefix[best]:
                mapping[cid] = by_prefix[best][n]
    report.append((sid, set_name, len(cards), best_hits, best))

# 4. Vérification : chaque scan est utilisé par la page de sa carte (« Dracaufeu (…) ») ;
#    le nom TCGdex doit figurer dans le titre d'une de ces pages.
names = {c['id']: c['name'] for d in details.values() for c in d.get('cards', [])}
usage = {}
todo = sorted(set(mapping.values()))
for i in range(0, len(todo), 50):
    batch = todo[i:i + 50]
    params = {'action': 'query', 'prop': 'fileusage', 'fulimit': 'max',
              'titles': '|'.join(f'Fichier:{f}' for f in batch)}
    while True:
        data = pokepedia(**params)
        for page in data['query']['pages'].values():
            f = page['title'].split(':', 1)[1].replace(' ', '_')
            usage.setdefault(f, []).extend(u['title'] for u in page.get('fileusage', []))
        if 'continue' not in data:
            break
        params.update(data['continue'])
        time.sleep(0.5)
    for f in batch:
        usage.setdefault(f, [])
    time.sleep(0.5)


def name_ok(cid, f):
    pages = usage.get(f, [])
    if not pages:
        return None  # inconnu : aucune page n'utilise le fichier
    first = norm(names.get(cid, '')).split()[:1]
    return bool(first) and any(first[0] in norm(t).split() for t in pages)


checks = defaultdict(lambda: [0, 0, 0])  # setId -> [ok, faux, inconnu]
for cid, f in list(mapping.items()):
    sid = cid.rsplit('-', 1)[0] if cid.rsplit('-', 1)[0] in sets else next(s for s in sets if cid.startswith(s + '-'))
    ok = name_ok(cid, f)
    checks[sid][0 if ok else 1 if ok is False else 2] += 1
for sid, (ok, bad, unknown) in checks.items():
    # Plus de 20 % de noms différents : mauvaise extension sur Poképédia, on écarte tout.
    drop_all = bad > 0.2 * (ok + bad + unknown)
    for cid in [c for c in mapping if c.startswith(sid + '-')]:
        if drop_all or name_ok(cid, mapping[cid]) is False:
            del mapping[cid]

ecrire(SORTIE / 'pokepedia_fr.json', json.dumps(dict(sorted(mapping.items())), ensure_ascii=False, indent=0))
print(f'\n{len(mapping)} / {total_missing} cartes trouvées sur Poképédia (après vérification des noms)\n')
for sid, set_name, n, hits, prefix in sorted(report, key=lambda r: -r[2]):
    ok, bad, unknown = checks.get(sid, (0, 0, 0))
    kept = sum(1 for c in mapping if c.startswith(sid + '-'))
    flag = '  ✗ écartée' if hits and not kept else ''
    print(f'  {sid:12} {set_name[:34]:34} {kept:4}/{n:<4} noms ok {ok:3} faux {bad:3} ?{unknown:3}  {prefix or "—"}{flag}')
