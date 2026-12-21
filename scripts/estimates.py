"""Prix estimés d'avant l'archive (à lancer une seule fois) : tendance américaine recalée sur Cardmarket.

Usage : python scripts/estimates.py <dossier> <sealed_catalog.json>

<dossier> contient :
- raw/AAAA-MM-JJ.json : un jour de TCGCSV par semaine, réduit à {"produit|version": prix du marché en dollars}
  (https://tcgcsv.com/faq#price-archive) ;
- map.json : [cardmarket, tcgplayer, type, motif, tampon, taille, carte] tirés de github.com/tcgdex/cards-database (MIT) ;
- anchors/*.json : fichiers de prix de Cardmarket plus anciens que l'archive, gardés par archive.org (30/12/2024 et
  17/06/2026) : l'estimation y passe par le vrai prix ;
- ecb.zip : cours de l'euro (https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist.zip).

Écrit estimates/<idProduct ÷ 200>.json, au format de history/ (centimes, 0 : pas de prix).
"""

import collections
import datetime as dt
import json
import math
import pathlib
import statistics as st
import sys
import zipfile

SHARD = 200
MIN_CARD = 200  # centimes : en dessous, les deux marchés ne se suivent plus
MIN_WEEKS = 4
MAX_DRIFT = 1.6  # rapport Cardmarket / TCGplayer le plus haut sur le plus bas, pendant les semaines communes
MAX_FACTOR = 3.0

REVERSE = ('Reverse Holofoil',)
PLAIN = ('Normal', 'Holofoil', 'Unlimited', 'Unlimited Holofoil')
SUBTYPES = {
    'normal': ('Normal', 'Unlimited', 'Holofoil', 'Unlimited Holofoil'),
    'holo': ('Holofoil', 'Unlimited Holofoil', 'Normal'),
}


def candidates(rows):
    """(cardmarket, t|h) → [(tcgplayer, versions possibles)], la version la plus simple d'abord."""
    out = collections.defaultdict(list)
    for cm, tcg, kind, foil, stamp, _size, _card in sorted(rows, key=lambda r: (bool(r[3]) + bool(r[4]))):
        if kind is None:
            out[cm, 't'].append((tcg, PLAIN))
            out[cm, 'h'].append((tcg, REVERSE))
        elif kind == 'reverse':
            out[cm, 'h'].append((tcg, ('Holofoil', *REVERSE) if foil else REVERSE))
        else:
            out[cm, 't'].append((tcg, SUBTYPES.get(kind, PLAIN)))
    return out


def sealed(catalog):
    """Produits scellés. Une même photo sert parfois à plusieurs produits : seul celui sans précision est gardé."""
    entries = [e for group in catalog['sets'].values() for e in group]
    other = catalog.get('other') or []
    entries += [e for group in other.values() for e in group] if isinstance(other, dict) else other
    shared = collections.defaultdict(dict)
    for e in entries:
        if isinstance(e, list) and len(e) > 3 and e[3]:
            shared[e[3]][e[0]] = e
    out = {}
    for tcg, products in shared.items():
        plain = [i for i, e in products.items() if not e[4]] if len(products) > 1 else list(products)
        if len(plain) == 1:
            out[plain[0], 't'] = [(tcg, ('Normal', 'Holofoil'))]
    return out


def rates(path):
    with zipfile.ZipFile(path) as z:
        lines = z.read(z.namelist()[0]).decode().splitlines()
    usd = lines[0].split(',').index('USD')
    known = {r[0]: float(r[usd]) for r in (line.split(',') for line in lines[1:]) if r[usd] != 'N/A'}

    def rate(day):
        d = dt.date.fromisoformat(day)
        while d.isoformat() not in known:  # week-end, jour férié
            d -= dt.timedelta(1)
        return known[d.isoformat()]

    return rate


def smooth(values):
    """Médiane de chaque prix et de ses deux voisins : une vente isolée ne fait pas de pic."""
    return [st.median(values[max(0, i - 1) : i + 2]) if 0 < i < len(values) - 1 else v for i, v in enumerate(values)]


def scale(points, day):
    """Rapport Cardmarket / TCGplayer un jour donné, entre ceux connus ([points] : date → rapport) : il glisse de l'un à
    l'autre, et reste le premier avant."""
    known = sorted(points)
    if day <= known[0]:
        return points[known[0]]
    after = next((d for d in known if d >= day), known[-1])
    before = max(d for d in known if d <= day)
    if before == after or day > known[-1]:
        return points[before]
    part = (day - before).days / (after - before).days
    return math.exp((1 - part) * math.log(points[before]) + part * math.log(points[after]))


def estimate(us, cm, minimum, anchors=None):
    """Prix estimés {jour: centimes} avant le premier relevé de [cm], ou la raison de l'écarter. [anchors] : vrais prix
    Cardmarket isolés, plus anciens (jour → centimes)."""
    ratios, level = [], []
    for day, price in us.items():
        d = dt.date.fromisoformat(day)
        near = [cm[k] for k in ((d + dt.timedelta(n)).isoformat() for n in range(-3, 4)) if k in cm]
        if near:
            ratios.append(st.median(near) / price)
            level.append(st.median(near))
    if len(ratios) < MIN_WEEKS:
        return 'sans semaines communes'
    if st.median(level) < minimum:
        return 'trop bon marché'
    if max(ratios) / min(ratios) > MAX_DRIFT:
        return 'rapport instable'
    factor = st.median(ratios)
    if not 1 / MAX_FACTOR <= factor <= MAX_FACTOR:
        return 'niveaux trop différents'
    past = [(d, p) for d, p in us.items() if d < min(cm)]
    if len(past) < MIN_WEEKS:
        return 'trop récent'
    past = [(dt.date.fromisoformat(d), v) for (d, _), v in zip(past, smooth([p for _, p in past]))]
    points = {dt.date.fromisoformat(min(cm)): factor}
    for day, price in (anchors or {}).items():
        day = dt.date.fromisoformat(day)
        near, value = min(past, key=lambda p: abs((p[0] - day).days))
        # Un prix sans rapport avec la suite (vente isolée) ne sert pas de repère.
        if abs((near - day).days) <= 4 and 1 / MAX_FACTOR <= price / value / factor <= MAX_FACTOR:
            points[near] = price / value
    return {d.isoformat(): max(1, round(v * scale(points, d))) for d, v in past}


def read_anchors(folder):
    out = {}
    for f in sorted(folder.glob('*.json')):
        guide = json.loads(f.read_text(encoding='utf-8'))
        out[guide['createdAt'][:10]] = {
            kind: {p['idProduct']: p[field] * 100 for p in guide['priceGuides'] if p.get(field)}
            for kind, field in (('t', 'trend'), ('h', 'trend-holo'))
        }
    return out


def main(work, catalog, root=pathlib.Path('.')):
    rate = rates(work / 'ecb.zip')
    weeks = {}
    for f in sorted((work / 'raw').glob('*.json')):
        r = rate(f.stem)
        weeks[f.stem] = {k: v * 100 / r for k, v in json.loads(f.read_text()).items()}
    archive = collections.defaultdict(dict)
    end = (dt.date.fromisoformat(max(weeks)) + dt.timedelta(3)).isoformat()
    for f in sorted((root / 'days').glob('*/*.json')):
        if f.stem <= end:
            data = json.loads(f.read_text())
            for kind in 'th':
                for i, price in data[kind].items():
                    archive[int(i), kind][f.stem] = price
    newest = weeks[max(weeks)]
    guides = read_anchors(work / 'anchors')
    wanted = [(k, v, MIN_CARD) for k, v in candidates(json.loads((work / 'map.json').read_text())).items()]
    products = sealed(json.loads(pathlib.Path(catalog).read_text(encoding='utf-8')))
    wanted += [(k, v, 1) for k, v in products.items()]
    kept, why = collections.defaultdict(dict), collections.Counter()
    for (cm, kind), options, minimum in wanted:
        key = next((f'{t}|{s}' for t, subs in options for s in subs if f'{t}|{s}' in newest), None)
        group = 'produits' if (cm, kind) in products else 'cartes'
        if key is None or (cm, kind) not in archive:
            why[group, 'sans prix'] += 1
            continue
        anchors = {d: g[kind][cm] for d, g in guides.items() if cm in g[kind]}
        result = estimate({d: p[key] for d, p in weeks.items() if key in p}, archive[cm, kind], minimum, anchors)
        if isinstance(result, str):
            why[group, result] += 1
        else:
            why[group, 'gardés'] += 1
            kept[cm][kind] = result
    out = root / 'estimates'
    out.mkdir(exist_ok=True)
    for f in out.glob('*.json'):
        f.unlink()
    shards = collections.defaultdict(dict)
    for cm, series in kept.items():
        shards[cm // SHARD][cm] = series
    for shard, items in shards.items():
        days = sorted({d for s in items.values() for v in s.values() for d in v})
        p = {str(i): {k: [v.get(d, 0) for d in days] for k, v in s.items()} for i, s in sorted(items.items())}
        (out / f'{shard}.json').write_text(json.dumps({'days': days, 'p': p}, separators=(',', ':')))
    for k, n in sorted(why.items()):
        print(*k, n, sep=' · ')
    print(len(shards), 'paquets')


if __name__ == '__main__':
    main(pathlib.Path(sys.argv[1]), sys.argv[2])
