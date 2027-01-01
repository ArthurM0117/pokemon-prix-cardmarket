"""Construit sealed_catalog.json : les produits scellés (displays, coffrets, bundles, Pokébox…), par
extension et hors extension.

Sources (fichiers publics, gratuits) :
- Cardmarket : liste des produits scellés (nom anglais, catégorie, extension Cardmarket) ; la liste des
  cartes à l'unité sert à relier une extension Cardmarket à une extension TCGdex (par le numéro
  Cardmarket d'une de ses cartes, que TCGdex fournit) ;
- TCGCSV (copie du catalogue TCGplayer) : photo de chaque produit (boîtes en version anglaise) ;
- PokéAPI : noms français des Pokémon, pour traduire les noms de produits (« Mega Dragonite ex » →
  « Méga-Dracolosse ex ») et pouvoir les chercher en français.

Pour chaque produit : type (display, coffret Dresseur d'Élite, Pokébox…), nombre de boosters quand il est
connu par le type, et numéro de photo TCGplayer quand le produit y est retrouvé. Les prix sont
ailleurs (`latest.json`).

Les produits que Cardmarket range hors des extensions (Pokébox, coffrets Premium, Ultra-Premium…) vont dans
« other » : gardés s'ils sont retrouvés chez TCGplayer (produits occidentaux), ou si leur groupe Cardmarket
l'est en majorité ; les produits asiatiques sont écartés.

    python scripts/catalogue/produits.py <dossier de sortie> [dossier de travail]

Le dossier de travail garde les réponses 20 h et les correspondances trouvées (*_matches.txt), pour les vérifier.
"""

import collections
import csv
import io
import json
import pathlib
import re
import sys
import tempfile
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor

from commun import TCGDEX, ecrire, lire, pokepedia

CACHE = pathlib.Path(sys.argv[2] if len(sys.argv) > 2 else tempfile.mkdtemp())

CARDMARKET = 'https://downloads.s3.cardmarket.com/productCatalog/productList'
TCGCSV = 'https://tcgcsv.com/tcgplayer/3'
POKEAPI_NAMES = 'https://raw.githubusercontent.com/PokeAPI/pokeapi/master/data/v2/csv/pokemon_species_names.csv'

# Catégories Cardmarket gardées (les pièces, lots et sets complets ne sont pas des produits à ouvrir).
CATEGORIES = {52, 53, 54, 1013, 1014, 1015, 1016, 1083}

# Produits asiatiques (versions japonaise, chinoise, coréenne…), écartés des produits hors extension.
ASIAN = re.compile(
    r'\b(japanese|japan|jp|korean|korea|chinese|china|simplified|traditional|taiwan|thai|indonesian|asia)\b'
    r'|^(csv?\d+\S*|cs\d\S*|\d+c|151c)\s*:',
    re.IGNORECASE,
)

# Sortie d'Écarlate et Violet : depuis, 9 boosters par coffret Dresseur d'Élite (11 au Pokémon Center), au
# lieu de 8 (10), dans toutes les langues.
MODERN_ERA = '2023-03-31'

# Correspondance TCGplayer exigée pour un produit hors extension (part des mots en commun).
MIN_SCORE = 0.6

# Part des produits d'un groupe Cardmarket hors extension retrouvés chez TCGplayer au-delà de laquelle
# ses autres produits sont gardés aussi (groupe de produits occidentaux).
WESTERN_GROUP = 0.4


def fetch(url, cache_name, parse):
    path = CACHE / cache_name
    if path.exists() and time.time() - path.stat().st_mtime < 20 * 3600:
        return parse(path.read_text(encoding='utf-8'))
    text = lire(url)
    if text is None:
        return None
    path.write_text(text, encoding='utf-8')
    return parse(text)


def get_json(url, cache_name):
    return fetch(url, cache_name, json.loads)


def norm(text):
    # « Trainer's » → « trainers » (et non « trainer s »).
    text = text.replace('’', '').replace("'", '')
    text = unicodedata.normalize('NFKD', text).encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z0-9]+', ' ', text).strip()


def expand_mega(name):
    """Cardmarket écrit « MCharizard EX » pour « Mega Charizard EX »."""
    return re.sub(r'\bM(?=[A-Z][a-z])', 'Mega ', name.replace('’', "'"))


def classify(name, category, modern, year=None):
    """(type, boosters) d'après le nom anglais du produit (la catégorie Cardmarket en dernier recours).
    [modern] : ère Écarlate et Violet et après (9 boosters par coffret Dresseur d'Élite). Une boîte vendue
    vide (« Empty ») n'a pas de boosters."""
    kind, boosters = _classify(name, category, modern, year)
    return kind, None if 'empty' in norm(name).split() else boosters


def digits(n):
    """« three pack » → « 3 pack » (TCGplayer écrit les nombres en toutes lettres, Cardmarket en chiffres)."""
    return re.sub(r'\b(two|three)(?= (?:pack|pin|booster))', lambda m: {'two': '2', 'three': '3'}[m.group(1)], n)


def _classify(name, category, modern, year):
    n = digits(norm(name))
    words = set(n.split())
    if 'case' in words:
        m = re.search(r'\b(\d+) (sleeved booster|booster box|elite trainer box)', n)
        per = {'sleeved booster': 1, 'booster box': 36, 'elite trainer box': 9 if modern else 8}
        return 'case', (int(m.group(1)) * per[m.group(2)]) if m else None
    if 'tech sticker' in n and 'display' not in words:
        # « Collection autocollant réajustable » : trois boosters, une carte promo et des autocollants. Vendue comme
        # tripack en France, sans que son nom anglais le dise. Son « Display » en contient plusieurs : un carton.
        return 'tripack', 3
    if 'half booster box' in n or re.search(r'\b18 boosters\b', n):
        return 'halfDisplay', 18
    if 'booster box' in n or 'booster display' in n:
        m = re.search(r'\b(\d+) boosters\b', n)
        return 'display', int(m.group(1)) if m else 36
    if 'elite trainer box' in n or category == 1016:
        if 'pokemon center' in n:
            return 'etb', 11 if modern else 10
        return 'etb', 9 if modern else 8
    if 'blisters' in words:
        words.add('blister')
    if 'display' in words and words & {'bundle', 'battle', 'tin', 'blister', 'sticker'}:
        return 'case', None  # carton de plusieurs produits
    if 'tin' in words or 'tins' in words or category == 1014:
        if re.search(r'\b(set of|bundle|\d+ pack)\b', n):
            return 'case', None  # lot de plusieurs Pokébox
        kind = 'miniTin' if 'mini' in words else 'tin'
        if 'empty' in words or 'chest' in words or 'deck shield' in n:
            return kind, None  # boîte vide, coffre au contenu variable, boîte de rangement
        if kind == 'miniTin':
            return kind, 2
        if 'ball' in words or 'pokeball' in words:
            return 'tin', 3  # boîtes Poké Ball, Repeat Ball…
        return 'tin', 4 if (year or 0) >= 2013 else None
    if 'booster bundle' in n:
        return 'bundle', 6
    if 'build battle' in n:
        return 'buildBattle', 4
    if category == 1083 or 'blister' in words:
        if re.search(r'\b3 pack\b', n):
            return 'tripack', 3
        if re.search(r'\b(1 pack|single pack)\b', n):
            return 'blister', 1
        m = re.search(r'\b(\d) pack\b', n)
        return 'blister', int(m.group(1)) if m else None
    if category == 52 or 'booster pack' in n or n.endswith(' booster') or 'sleeved booster' in n:
        return 'booster', 1
    if 'deck' in words or category == 54:
        return 'deck', None
    if 'trainer kit' in n or category == 1013:
        return 'kit', None
    return 'box', None


# Expression du type dans le nom anglais, retirée pour ne garder que ce qui distingue le produit.
TYPE_WORDS = {
    'display': r'booster box|booster display',
    'halfDisplay': r'booster box \(18 boosters\)|half booster box',
    'etb': r'elite trainer box',
    'bundle': r'booster bundle',
    'buildBattle': r'build & battle box|build and battle box',
    'tripack': r'3-pack blister|3 pack blister',
    'booster': r'sleeved booster pack|booster pack|sleeved booster|booster',
    'tin': r'\btins?\b',
    'miniTin': r'\bmini tins?\b|\btins?\b',
    'case': r'',
}


def detail_of(name, kind, english_set):
    """« Destined Rivals: Kangaskhan 3-Pack Blister » → « Kangaskhan » ; « … Booster Box » → « » ;
    « Mega Forces Tins: Mega Dragonite ex Tin » → « Mega Forces: Mega Dragonite ex »."""
    rest = expand_mega(name)
    empty = re.search(r'\bempty\b', rest, re.IGNORECASE) is not None
    rest = re.sub(r'\s*\bempty\b', '', rest, flags=re.IGNORECASE)
    if english_set and rest.lower().startswith(english_set.lower()):
        rest = rest[len(english_set):]
    rest = rest.strip(' :-–')
    if TYPE_WORDS.get(kind):
        rest = re.sub(TYPE_WORDS[kind], '', rest, flags=re.IGNORECASE)
    rest = rest.replace('[', '').replace(']', '').replace('""', '"')
    if kind == 'tripack':
        rest = re.sub(r'\btech sticker collection\b', '(autocollants)', rest, flags=re.IGNORECASE)
    rest = re.sub(r'\(\s*\)', '', rest)
    rest = re.sub(r'\s+', ' ', rest)
    rest = re.sub(r' ([:,])', r'\1', rest).strip(' :-–')
    # Anciens tripacks : « Black & White: 3-Pack Blister (Snivy) » → « Snivy », pas « (Snivy) ».
    rest = re.sub(r'(^|: )\(([^()]*)\)$', r'\1\2', rest)
    # Pokébox : le Pokémon d'abord, la gamme ensuite (« Méga-Dracolosse ex (Mega Forces) »), lisible sur une tuile.
    if kind in ('tin', 'miniTin') and ': ' in rest:
        line, pokemon = rest.split(': ', 1)
        rest = f'{pokemon} ({line})'
    if empty:
        rest = f'{rest} (vide)'.strip()
    return rest.replace('Pokemon', 'Pokémon')


# Photo de secours quand TCGplayer n'a pas le produit (ex. les demi-displays, propres à l'Europe).
# Une variante de booster (« Sleeved Booster », « Sampling Pack (3 Cards) »…) prend la photo du booster.
FALLBACK_IMAGE = {'halfDisplay': 'display', 'case': 'display', 'booster': 'booster'}

# Photos corrigées à la main (numéro Cardmarket → numéro TCGplayer), quand le rapprochement par les noms se trompe :
# « MRayquaza EX Premium Collection » (2015) prenait la « Mega Rayquaza ex Premium Tournament Collection » de 2025.
# Cartons de « Tech Sticker Collection » : celui des Destinées de Paldea n'a pas de photo chez TCGplayer (None), celui de
# Héros Transcendants y porte un autre nom d'extension.
MANUAL_IMAGES = {286964: 100500, 756233: None, 860564: 681333}

# Fiches Poképédia reliées à la main (numéro Cardmarket → titre de la fiche), quand les deux noms ont trop peu de mots
# en commun : Cardmarket nomme la carte promo (« Erika's Tangela »), la fiche la Championne d'Arène (« Erika ») ;
# « Genie Trio » pour trois Pokémon ; fiche sans nom anglais… Ou quand l'année ne colle pas : anciens tripacks ajoutés
# chez Cardmarket bien après leur sortie. Chaque photo a été regardée. Deux versions chez Cardmarket peuvent avoir la
# même fiche : il n'existe qu'une version française.
MANUAL_PAGES = {
    860563: 'Collection Méga-Évolution Héros Transcendants Okuba',
    864105: 'Collection Méga-Évolution Héros Transcendants Erika',
    585929: 'Duopack Regice, Registeel et Regirock',
    605980: 'Duopack Boréas, Fulguris et Démétéros',
    669138: 'Duopack Artikodin de Galar, Électhor de Galar et Sulfura de Galar',
    818378: 'Duopack Félicanis, Fortusimia et Favianos',
    841987: 'Duopack Tokopiyon',
    876862: 'Duopack Mystherbe, Ortide et Rafflesia',
    903835: 'Duopack Ectoplasma, Marshadow et Mimiqui de la Team Rocket',
    585726: 'Duopack Ronflex, Morpeko et Verpom',
    725819: 'Duopack Carmadura, Vrombotor et Tomberro',
    747245: 'Duopack Artikodin, Électhor et Sulfura',
    776347: 'Duopack Cléopsytra',
    867795: 'Duopack Raikou',
    867796: 'Duopack Raikou',
    899353: 'Duopack Zarude',
    899366: 'Duopack Zarude',
    895577: 'Collection Ultra-Premium 30e Anniversaire Journée',
    895578: 'Collection Ultra-Premium 30e Anniversaire Soirée',
    586017: 'Tripack SL01 Togedemaru',
    586018: 'Tripack SL01 Flamiaou',
    716084: 'Tripack NB10 Genesect',
    800888: 'Tripack EB04 Ouistempo',
    927434: 'Tripack NB07 Pingoléon',
    927435: 'Tripack NB07 Tranchodon',
    927444: 'Tripack NB08 Feunard',
    927445: 'Tripack NB08 Pharamp',
    927453: 'Tripack NB10 Lucario',
}

# Nom français préféré à celui de la fiche : Poképédia appelle « Collection » les deux premiers, les boutiques non ; les
# autres sont deux versions d'un même duopack.
MANUAL_NAMES = {
    860563: "Duopack Dodoala d'Okuba",
    864105: "Duopack Saquedeneu d'Erika",
    867795: 'Duopack Raikou (version 1)',
    867796: 'Duopack Raikou (version 2)',
    899353: 'Duopack Zarude (version 1)',
    899366: 'Duopack Zarude (version 2)',
}

# Seconde passe, sans exiger le même type des deux côtés (Cardmarket range les « Tech Sticker Collection »
# parmi les blisters, TCGplayer parmi les coffrets) : part des mots distinctifs en commun exigée.
LOOSE_SCORE = 0.75

# Chez TCGplayer, pas le produit lui-même : carte à code, carton, lot de plusieurs.
NOT_THE_PRODUCT = re.compile(r'^code card|\bcases?\b|\bset of\b|\bbundle of\b|\(set\)', re.IGNORECASE)


def pack_count(name):
    """Nombre de boosters écrit dans le nom (« 2-Pack Blister » → '2'), None sinon."""
    m = re.search(r'\b(\d+|two|three) (?:pack|booster)', norm(name))
    return {'two': '2', 'three': '3'}.get(m.group(1), m.group(1)) if m else None


# Types qu'un autre type ne remplace jamais (un display n'est pas un booster, une Pokébox pas un coffret).
STRICT_KINDS = {'display', 'halfDisplay', 'case', 'etb', 'bundle', 'buildBattle', 'tin', 'miniTin', 'deck', 'kit'}


def years(name):
    return set(re.findall(r'\b(?:19|20)\d\d\b', name))


def numbers(name):
    """Nombres du nom hors nombre de boosters et de cartes (« Series 1 », « Version 2 »)."""
    n = re.sub(r'\b\d+ (?:pack|booster|boosters|cards?)\b', ' ', digits(norm(name)))
    return set(re.findall(r'\b\d+\b', n))


def loose_image(name, kind, set_names, candidates, min_score=LOOSE_SCORE, min_words=1):
    """Photo TCGplayer d'un produit dont TCGplayer donne un autre type (blister ↔ coffret, booster ↔ « Fun
    Pack ») : le meilleur candidat, s'il partage assez de mots distinctifs, a le même nombre de boosters (quand
    les deux l'écrivent), la même année, et n'est pas à égalité avec un autre. Renvoie (numéro, nom TCGplayer,
    score) ou None."""
    want = detail_tokens(name, set_names)
    if len(want) < min_words:
        return None
    count = pack_count(name)
    scored = []
    for c in candidates:
        if bool(NOT_THE_PRODUCT.search(c['name'])) != bool(NOT_THE_PRODUCT.search(name)):
            continue
        other_kind = classify(c['name'], 0, True)[0]
        if other_kind != kind and (kind in STRICT_KINDS or other_kind in STRICT_KINDS or other_kind == 'booster'):
            continue
        if count and pack_count(c['name']) not in (None, count):
            continue
        if years(c['name']) != years(name):
            continue
        if numbers(c['name']) and numbers(name) and numbers(c['name']) != numbers(name):
            continue
        have = detail_tokens(c['name'], set_names)
        if have:
            scored.append((len(want & have) / len(want | have), c['productId'], c['name']))
    scored.sort(reverse=True)
    if not scored or scored[0][0] < min_score:
        return None
    if len(scored) > 1 and scored[1][0] == scored[0][0]:
        return None
    score, product, title = scored[0]
    return product, title, score


def detail_tokens(name, set_names):
    """Mots qui distinguent un produit des autres du même type (Pokémon du blister, nom du coffret…)."""
    n = digits(norm(expand_mega(name)))
    for s in set_names:
        if s:
            n = n.replace(norm(s), ' ')
    generic = {
        'booster', 'boosters', 'box', 'pack', 'packs', 'blister', 'blisters', 'elite', 'trainer', 'bundle',
        'build', 'battle', 'case', 'half', 'the', 'pokemon', 'tcg', 'cards', 'card', 'and',
        'exclusive', 'premium', 'checklane', 'tin', 'tins', 'collection',
    }
    return {t for t in n.split() if t not in generic and not t.isdigit()}


REGIONS = {'Alolan': "d'Alola", 'Galarian': 'de Galar', 'Hisuian': 'de Hisui', 'Paldean': 'de Paldea'}


def french_translator():
    """Remplace les noms anglais des Pokémon par leurs noms français (Méga-évolutions et formes régionales
    comprises), en une seule passe."""
    rows = fetch(POKEAPI_NAMES, 'pokeapi_species_names.csv', lambda t: list(csv.DictReader(io.StringIO(t))))
    by_lang = collections.defaultdict(dict)
    for r in rows:
        by_lang[r['local_language_id']][r['pokemon_species_id']] = r['name'].replace('’', "'")
    fr, en = by_lang['5'], by_lang['9']
    names = {en[i]: fr[i] for i in en if i in fr}
    alternatives = '|'.join(re.escape(n) for n in sorted(names, key=len, reverse=True))
    pattern = re.compile(
        rf"(?<![A-Za-z])(?:(Mega) |({'|'.join(REGIONS)}) )?({alternatives})(?: ([XY])(?![A-Za-z]))?(?![A-Za-z])"
    )

    def replace(m):
        mega, region, name, xy = m.groups()
        french = names[name]
        if mega:
            french = f'Méga-{french}'
        if xy:
            french = f'{french} {xy}'
        if region:
            french = f'{french} {REGIONS[region]}'
        return french

    return lambda text: pattern.sub(replace, text.replace('’', "'"))


# ---------------------------------------------------------------------------------------------------------
# Poképédia : fiches des produits vendus en France (modèle « Infobox Produit JCC »), avec leur nom français,
# leur nombre de boosters et, pour beaucoup, les boosters de chaque extension (version française).

def pokepedia_pages():
    """Wikitexte de chaque fiche produit de Poképédia : {titre: wikitexte} (mis en cache comme le reste)."""
    path = CACHE / 'pokepedia_products.json'
    if path.exists() and time.time() - path.stat().st_mtime < 20 * 3600:
        return json.loads(path.read_text(encoding='utf-8'))
    titles, more = [], {}
    while True:
        data = pokepedia(**{
            'action': 'query', 'list': 'embeddedin', 'eititle': 'Modèle:Infobox Produit JCC',
            'eilimit': 500, 'einamespace': 0, **more,
        })
        titles += [p['title'] for p in data['query']['embeddedin']]
        if 'continue' not in data:
            break
        more = {'eicontinue': data['continue']['eicontinue']}
    pages = {}
    for i in range(0, len(titles), 50):
        data = pokepedia(**{
            'action': 'query', 'prop': 'revisions', 'rvprop': 'content', 'rvslots': 'main',
            'titles': '|'.join(titles[i:i + 50]),
        })
        for page in data['query']['pages'].values():
            revision = (page.get('revisions') or [{}])[0]
            pages[page['title']] = revision.get('slots', {}).get('main', {}).get('*', '')
        time.sleep(0.5)
    path.write_text(json.dumps(pages, ensure_ascii=False), encoding='utf-8')
    return pages


WIKI_LINK = re.compile(r'\[\[([^\]|]+)(?:\|[^\]]*)?\]\]')
NUMBER_WORDS = {'un': 1, 'une': 1, 'deux': 2, 'trois': 3, 'quatre': 4, 'cinq': 5, 'six': 6, 'huit': 8, 'dix': 10}


def infobox_field(wikitext, name):
    m = re.search(r'^\|\s*' + re.escape(name) + r'\s*=([^\n]*)', wikitext, re.M)
    return m.group(1).strip() if m else None


def strip_wiki(text):
    """« Mega Charizard X{{Symbole JCC|ex Méga}} Ultra-Premium Collection » → « Mega Charizard X ex Ultra-Premium
    Collection »."""
    def symbol(m):
        s = m.group(1).split('|')[0].strip()
        noms = {'ex Méga': 'ex', 'ex Téracristal': 'ex', 'GX Ultra-Chimère': 'GX', 'GX ESCOUADE': 'GX', 'Méga': 'Mega '}
        return f' {noms.get(s, s)} '
    text = re.sub(r'\{\{[Ss]ymbole JCC\|([^}]*)\}\}', symbol, text)
    text = re.sub(r'\{\{[^}]*\}\}', ' ', text)
    text = WIKI_LINK.sub(lambda m: m.group(0)[2:-2].split('|')[-1], text)
    text = re.sub(r'<[^>]*>', ' ', text.replace("'''", '').replace("''", ''))
    return re.sub(r'\s+', ' ', text).strip()


def french_title(wikitext, page_title):
    """Nom français du produit : celui de l'infobox (symboles « -ex » et exposants compris), sinon le titre de la
    page."""
    name = infobox_field(wikitext, 'nom') or page_title
    name = re.sub(r'\{\{[Ss]ymbole JCC\|([^}|]*)[^}]*\}\}', lambda m: '-' + m.group(1).split()[0], name)
    name = re.sub(r'<sup>([^<]*)</sup>', r'\1', name)
    return strip_wiki(name)


def booster_contents(wikitext, set_of_page):
    """Boosters d'un exemplaire par extension, d'après la section du contenu (version française, pas « Dans les
    autres pays ») : {extension: nombre}. Quand les extensions sont au choix (« parmi les extensions », « plusieurs
    combinaisons possibles »), le nombre de chacune est 0. None si une extension n'est pas reconnue ou si des
    boosters n'ont pas d'extension dite."""
    main = re.split(r'==\s*Dans les autres pays', wikitext)[0]
    lines = main.splitlines()
    contents = collections.Counter()
    pool = False
    i = 0
    while i < len(lines):
        line = lines[i]
        i += 1
        if not re.match(r'\*[^*]', line) or 'booster' not in line.lower():
            continue
        m = re.match(r'\*\s*(\d+|[A-Za-z]+)\b', line)
        if not m:
            continue
        count = int(m.group(1)) if m.group(1).isdigit() else NUMBER_WORDS.get(m.group(1).lower())
        if count is None:
            continue
        subs = []
        while i < len(lines) and lines[i].startswith('**'):
            subs.append(lines[i])
            i += 1
        if subs:
            items = []
            for sub in subs:
                found = [s for s in (set_of_page(p) for p in WIKI_LINK.findall(sub)) if s]
                times = re.search(r'\(\s*[×x]\s*(\d+)\s*\)', sub)
                if not found:
                    return None
                items.append((found[0], int(times.group(1)) if times else None))
            choice = re.search(r'parmi|possibles|\bou\b|vari', line)
            if not choice and all(n for _, n in items) and sum(n for _, n in items) == count:
                for set_id, n in items:
                    contents[set_id] += n
            else:
                pool = True
                for set_id, _ in items:
                    contents[set_id] += 0
            continue
        found = [s for s in (set_of_page(p) for p in WIKI_LINK.findall(line)) if s]
        if len(set(found)) != 1:
            return None  # « 4 boosters ; », « de la série XY » : extension inconnue
        contents[found[0]] += count
    if not contents:
        return None
    return {s: 0 for s in contents} if pool else dict(contents)


def pokepedia_products(set_ids_by_name):
    """Produits de Poképédia : [(nom anglais, nom français, boosters, contenu, année, fichier de la photo, titre de la
    fiche)]. Une fiche sans nom anglais ne sert que si elle est reliée à la main ([MANUAL_PAGES])."""
    def set_of_page(page):
        if page.lower().startswith('série'):
            return None  # « 3 boosters de la série XY » : extensions de toute une série, pas une seule
        page = re.sub(r'\s*\((JCC|extension)\)$', '', page.strip())
        n = norm(page)
        if n in set_ids_by_name:
            return set_ids_by_name[n]
        # « Écarlate et Violet Flammes Obsidiennes » → « Flammes Obsidiennes » (nom de l'extension chez TCGdex).
        best = max((name for name in set_ids_by_name if n.endswith(' ' + name)), key=len, default=None)
        return set_ids_by_name[best] if best else None

    products = []
    for title, wikitext in pokepedia_pages().items():
        english = infobox_field(wikitext, 'nomen') or ''
        if not english and title not in MANUAL_PAGES.values():
            continue
        boosters = infobox_field(wikitext, 'nombre de boosters') or ''
        boosters = int(boosters) if boosters.isdigit() else None
        # Une page pour plusieurs produits (séries de Boîtes Poké Ball…) : contenu variable, pas repris.
        contents = None if 'Subobject' in wikitext else booster_contents(wikitext, set_of_page)
        if contents is None and boosters and (extension := infobox_field(wikitext, 'extension')):
            if set_id := set_of_page(extension):
                contents = {set_id: boosters}
        if contents and boosters and all(contents.values()) and sum(contents.values()) != boosters:
            contents = {s: 0 for s in contents}  # nombres qui ne collent pas : extensions seulement
        if contents and boosters is None and all(contents.values()):
            boosters = sum(contents.values())
        date = infobox_field(wikitext, 'date-france') or infobox_field(wikitext, 'date-amnord') or ''
        year = re.search(r'(\d{4})-\d\d-\d\d', date)
        image = re.search(r'\[\[(?:Fichier|File|Image)\s*:\s*([^|\]]+)', infobox_field(wikitext, 'image') or '')
        products.append((strip_wiki(english), french_title(wikitext, title), boosters, contents,
                         int(year.group(1)) if year else None, image.group(1).strip() if image else None, title))
    return products


# Mots qui ne distinguent pas deux produits, et ceux qu'on écrit de plusieurs façons.
NAME_NOISE = {'pokemon', 'tcg', 'the', 'and', 'of', 'with', 'eu', 'version', 'a'}
NAME_SPELLING = {
    'three': '3', 'two': '2', 'blisters': 'blister', 'tins': 'tin', 'collections': 'collection', 'boxes': 'box',
    'packs': 'pack', 'decks': 'deck',
}
# Gammes que Poképédia écrit devant le nom de l'extension (« Scarlet & Violet Paldea Evolved Elite Trainer Box »).
SERIES_WORDS = [
    ('scarlet', 'violet'), ('sword', 'shield'), ('sun', 'moon'), ('black', 'white'), ('mega', 'evolution'),
    ('xy',), ('heartgold', 'soulsilver'), ('diamond', 'pearl'),
]


def name_tokens(name):
    words = [NAME_SPELLING.get(w, w) for w in norm(expand_mega(name)).split()]
    # Codes d'extension français (« EV02 », « ME05 ») : Cardmarket ne les écrit pas.
    return {w for w in words if w not in NAME_NOISE and not re.fullmatch(r'(ev|me|eb|sl|nb|bw|sv|swsh|sm)\d+', w)}


# Mots dont l'absence chez Cardmarket n'empêche pas de reconnaître un produit.
LOOSE_WORDS = {'premium', 'collection', 'box', 'figure', 'pin', 'special', 'set', 'jumbo', 'poster', 'binder'}


# Mots d'un nom Cardmarket qui désignent une autre édition que celle de la fiche Poképédia.
OTHER_EDITION = {'center', 'display', 'case', 'us', 'costco', 'plus'}


def match_score(pokepedia, cardmarket):
    """Part des mots de la fiche Poképédia présents dans le nom Cardmarket, l'inverse, et les mots de la fiche
    absents chez Cardmarket."""
    p, c = set(pokepedia), cardmarket
    for series in SERIES_WORDS:
        if all(w in p for w in series) and not all(w in c for w in series):
            p -= set(series)
    if not p or not c:
        return 0, 0, p
    common = len(p & c)
    return common / len(p), common / len(c), p - c


# Types propres à une extension, que le nom du type suffit à désigner : leur nom reste « Display »,
# « Tripack · Kangourex »… ; les autres prennent le nom français de Poképédia.
SET_KINDS = {'display', 'halfDisplay', 'etb', 'bundle', 'buildBattle', 'tripack', 'booster', 'case'}


def pokepedia_kind(english):
    english = re.sub(r'\bthree\b', '3', re.sub(r'\btwo\b', '2', english, flags=re.I), flags=re.I)
    return classify(english, 0, True)[0]


def enrich_from_pokepedia(catalog, other, sealed, set_ids_by_name):
    """Complète les produits retrouvés sur Poképédia (par leur nom anglais) : nom français, nombre de boosters et
    boosters de chaque extension. Un produit hors extension dont les boosters sont tous d'une même extension
    rejoint celle-ci ; un produit qui en mêle plusieurs garde leur liste (7e colonne : {extension: nombre}, 0 quand
    elles sont au choix). Écrit pokepedia_matches.txt pour vérifier les correspondances."""
    products = pokepedia_products(set_ids_by_name)
    entries = [(name_tokens(e[0]), pokepedia_kind(e[0]), e) for e in products if e[0]]
    by_title = {e[6]: e for e in products}
    by_id = {p['idProduct']: p for p in sealed}
    rows = [(set_id, row) for set_id, rs in catalog.items() for row in rs] + [(None, row) for row in other]

    matches = {}
    for set_id, row in rows:
        if row[4].endswith('(vide)'):
            continue  # boîte vendue vide : ni boosters ni contenu, même si sa fiche décrit la boîte pleine
        if manual := by_title.get(MANUAL_PAGES.get(row[0])):
            matches[row[0]] = manual
            continue
        product = by_id[row[0]]
        have = name_tokens(product['name'])
        added = int((product.get('dateAdded') or '0')[:4] or 0)
        best, best_score = None, 0
        for tokens, kind, entry in entries:
            if kind != row[1]:
                continue
            a, b, missing = match_score(tokens, have)
            if row[1] in SET_KINDS:
                # Produit d'extension : le même nom exactement (« Elite Trainer Box » de Méga-Évolution n'est pas celle
                # d'une autre extension, ni celle du Pokémon Center).
                if a < 1 or b < 1:
                    continue
            # Tous les mots de la fiche dans le nom Cardmarket, sauf des mots communs à beaucoup de produits
            # (« Premium », « Collection »…) : un nom de Pokémon différent écarte le produit. Un carton, la version
            # américaine ou celle du Pokémon Center sont d'autres produits.
            elif not (b >= 0.6 and (a == 1 or (a >= 0.75 and missing <= LOOSE_WORDS))) or have & OTHER_EDITION - tokens:
                continue
            # Date d'ajout chez Cardmarket proche de la sortie (sauf les très anciens produits, ajoutés en 2007).
            if entry[4] and added > 2008 and not entry[4] - 1 <= added <= entry[4] + 1:
                continue
            if a + b > best_score:
                best, best_score = entry, a + b
        if best:
            matches[row[0]] = best

    uses = collections.Counter(id(e) for e in matches.values())
    log, moved, images = [], [], {}
    for set_id, row in rows:
        entry = matches.get(row[0])
        if not entry:
            continue
        english, french, boosters, contents, _, image, _ = entry
        french = MANUAL_NAMES.get(row[0], french)
        notes = []
        # Nom français et photo : seulement pour un produit à lui seul sur sa page (une page pour 8 mini Pokébox ne les
        # distingue pas), ou relié à la main.
        sure = uses[id(entry)] == 1 or row[0] in MANUAL_PAGES
        while len(row) < 7:
            row.append(None)
        if row[1] not in SET_KINDS and sure:
            row[5] = french
        # Photo française de la fiche, pour un produit sans photo TCGplayer.
        if row[3] is None and image and sure:
            images[row[0]] = image
            notes.append(f'photo {image}')
        if contents and all(contents.values()):
            boosters = sum(contents.values())
        if boosters and row[2] != boosters:
            notes.append(f'boosters {row[2]} → {boosters}')
            row[2] = boosters
        if contents:
            if len(contents) == 1 and all(contents.values()):
                only = next(iter(contents))
                if set_id is None and only in catalog:
                    moved.append((row, only))
                    notes.append(f'→ {only}')
            elif set_id is None or set(contents) != {set_id}:
                row[6] = contents
        while len(row) > 5 and row[-1] is None:
            row.pop()
        log.append(f'{row[0]}\t{by_id[row[0]]["name"]}\t⇐ {french} ({english})\t{contents}\t{" ".join(notes)}')
    for row, set_id in moved:
        other.remove(row)
        catalog[set_id].append(row)
    (CACHE / 'pokepedia_matches.txt').write_text('\n'.join(sorted(log)), encoding='utf-8')
    mixed = sum(1 for _, r in rows if len(r) > 6)
    print(f'Poképédia : {len(products)} fiches, {len(matches)} produits retrouvés, {mixed} avec boosters de '
          f'plusieurs extensions, {len(moved)} rattachés à leur extension, {len(images)} photos')
    return images


def group_key(name):
    """Nom de groupe TCGplayer comparable aux noms anglais TCGdex : « SWSH01: Sword & Shield Base Set » →
    « swsh01 sword shield »."""
    n = ' '.join(w for w in norm(name).split() if w != 'and')
    return re.sub(r' base set$', '', n)


def year_of(product):
    return int((product.get('dateAdded') or '0')[:4] or 0)


def main():
    CACHE.mkdir(parents=True, exist_ok=True)
    sealed = get_json(f'{CARDMARKET}/products_nonsingles_6.json', 'cm_nonsingles.json')['products']
    singles = get_json(f'{CARDMARKET}/products_singles_6.json', 'cm_singles.json')['products']
    expansion_of_card = {p['idProduct']: p['idExpansion'] for p in singles}
    to_french = french_translator()

    sets = get_json(f'{TCGDEX}/fr/sets', 'tcgdex_sets.json')

    def link(s):
        """Extension Cardmarket et nom anglais d'une extension TCGdex."""
        detail = get_json(f'{TCGDEX}/fr/sets/{s["id"]}', f'set_{s["id"]}.json') or {}
        expansion = None
        for card in (detail.get('cards') or [])[:4]:
            c = get_json(f'{TCGDEX}/fr/cards/{card["id"]}', f'card_{card["id"]}.json') or {}
            ids = [((c.get('pricing') or {}).get('cardmarket') or {}).get('idProduct')]
            ids += [(v.get('thirdParty') or {}).get('cardmarket') for v in c.get('variants_detailed') or []]
            expansion = next((expansion_of_card[i] for i in ids if i in expansion_of_card), None)
            if expansion:
                break
        english = (get_json(f'{TCGDEX}/en/sets/{s["id"]}', f'set_en_{s["id"]}.json') or {}).get('name')
        official = (detail.get('cardCount') or {}).get('official') or 0
        # Ère Écarlate et Violet et après, d'après la date de sortie (le code ne suffit pas : « 30th »).
        modern = (detail.get('releaseDate') or '') >= MODERN_ERA or s['id'].startswith(('sv', 'me'))
        return s['id'], expansion, english, official, modern

    with ThreadPoolExecutor(8) as pool:
        links = list(pool.map(link, sets))
    # Une extension Cardmarket peut regrouper plusieurs extensions TCGdex (extension et sa Galerie de
    # dresseurs) : les produits vont à la plus grande.
    set_of_expansion = {}
    size_of = {}
    english_name = {}
    modern_set = {}
    def rank(set_id):
        # À taille égale, l'extension principale (identifiant le plus court : « cel25 » plutôt que « cel25cc »),
        # puis l'ordre alphabétique : le même choix d'une fois sur l'autre, quel que soit l'ordre de TCGdex.
        return size_of[set_id], -len(set_id), [-ord(c) for c in set_id]

    for set_id, expansion, english, official, modern in links:
        english_name[set_id] = english
        modern_set[set_id] = modern
        size_of[set_id] = official
        if expansion and (expansion not in set_of_expansion or rank(set_id) > rank(set_of_expansion[expansion])):
            set_of_expansion[expansion] = set_id

    # Groupes TCGplayer (TCGCSV) : retrouvés par le nom anglais de l'extension (le plus proche l'emporte :
    # « Evolutions » est « XY - Evolutions », pas « SV: Prismatic Evolutions »).
    groups = get_json(f'{TCGCSV}/groups', 'tcgcsv_groups.json')['results']
    group_of_set = {}
    for set_id, english in english_name.items():
        if not english:
            continue
        target = group_key(english)
        candidates = [g for g in groups if group_key(g['name']) == target or group_key(g['name']).endswith(' ' + target)]
        if candidates:
            group_of_set[set_id] = min(candidates, key=lambda g: len(group_key(g['name'])))['groupId']

    def tcg_products(group_id):
        data = get_json(f'{TCGCSV}/{group_id}/products', f'tcg_{group_id}.json') or {}
        return [
            p for p in data.get('results', [])
            if not any(e.get('name') == 'Number' for e in p.get('extendedData', []))
            and not p['name'].startswith('Code Card')
        ]

    all_groups = [g['groupId'] for g in groups]
    with ThreadPoolExecutor(8) as pool:
        tcg = dict(zip(all_groups, pool.map(tcg_products, all_groups)))

    def best_image(name, kind, candidates, set_names):
        want = detail_tokens(name, set_names)
        best, best_score = None, 0.0
        for c, c_kind, have in candidates:
            if c_kind != kind:
                continue
            score = 1.0 if want == have else len(want & have) / max(len(want | have), 1)
            if score > best_score:
                best, best_score = c, score
        return best, best_score, want

    def indexed(products):
        return [(c, classify(c['name'], 0, True)[0], None) for c in products]

    catalog = {}
    for p in sealed:
        set_id = set_of_expansion.get(p['idExpansion'])
        if not set_id or p['idCategory'] not in CATEGORIES:
            continue
        kind, boosters = classify(p['name'], p['idCategory'], modern_set[set_id], year_of(p))
        english = english_name.get(set_id)
        candidates = [
            (c, k, detail_tokens(c['name'], [english])) for c, k, _ in indexed(tcg.get(group_of_set.get(set_id), []))
        ]
        best, score, want = best_image(p['name'], kind, candidates, [english])
        # Produit sans détail (display, bundle…) : le seul candidat du même type convient.
        image = best['productId'] if best and (score >= 0.5 or (not want and score == 1.0)) else None
        detail = to_french(detail_of(p['name'], kind, english))
        catalog.setdefault(set_id, []).append([p['idProduct'], kind, boosters, image, detail])

    names = {p['idProduct']: p['name'] for p in sealed}
    sets_of_group = collections.defaultdict(set)
    for s, g in group_of_set.items():
        sets_of_group[g].add(s)
    group_of_product = {c['productId']: g for g in all_groups for c in tcg[g]}

    def foreign(candidate, set_id):
        others = sets_of_group.get(group_of_product[candidate['productId']], set())
        return not others or any(s.startswith(set_id) or set_id.startswith(s) for s in others)

    flat = [c for g in all_groups for c in tcg[g]]
    loose_log = []
    for set_id, rows in catalog.items():
        candidates = tcg.get(group_of_set.get(set_id), [])
        english = [english_name.get(set_id)]
        for row in rows:
            if row[3] is not None:
                continue
            # D'abord le groupe TCGplayer de l'extension, puis tous (« Shining Fates: Shiny Vault » n'a que des
            # cartes, ses coffrets sont dans « Shining Fates »).
            # Ailleurs que dans son groupe, le nom de l'extension doit figurer dans celui du produit.
            words = set(norm(english[0] or '').split())
            found = loose_image(names[row[0]], row[1], english, candidates) or (
                words
                and loose_image(
                    names[row[0]], row[1], english, [c for c in flat if words <= set(norm(c['name']).split())]
                )
            )
            # Sinon, n'importe où, mais seulement le même nom exactement, d'au moins deux mots distinctifs
            # (« Mega Rayquaza ex Premium Tournament Collection »).
            # Hors des groupes d'autres extensions (« Kanto Two Pack Blister » de Tempête Plasma n'est pas celui
            # de XY) ; ceux d'une extension sœur (swsh4.5 pour swsh4.5sv) comptent.
            found = found or loose_image(
                names[row[0]], row[1], english, [c for c in flat if foreign(c, set_id)], min_score=1.0, min_words=2
            )
            if found:
                row[3] = found[0]
                loose_log.append(f'{row[0]}\t{set_id}\t{names[row[0]]}\t{found[1]} ({found[0]})\t{found[2]:.2f}')

    for rows in catalog.values():
        for row in rows:
            if row[3] is None and row[1] in FALLBACK_IMAGE:
                row[3] = next((r[3] for r in rows if r[1] == FALLBACK_IMAGE[row[1]] and r[3]), None)

    # Produits hors extension : cherchés parmi tous les produits TCGplayer.
    everything = [(c, k, detail_tokens(c['name'], [])) for g in all_groups for c, k, _ in indexed(tcg[g])]
    loose = [
        p for p in sealed
        if p['idExpansion'] not in set_of_expansion and p['idCategory'] in CATEGORIES and not ASIAN.search(p['name'])
    ]
    found = {}
    for p in loose:
        kind, boosters = classify(p['name'], p['idCategory'], (p.get('dateAdded') or '') >= MODERN_ERA, year_of(p))
        best, score, _ = best_image(p['name'], kind, everything, [])
        found[p['idProduct']] = (kind, boosters, best['productId'] if best and score >= MIN_SCORE else None)
    share = collections.defaultdict(lambda: [0, 0])
    for p in loose:
        share[p['idExpansion']][0] += 1
        share[p['idExpansion']][1] += found[p['idProduct']][2] is not None
    other = []
    for p in loose:
        kind, boosters, image = found[p['idProduct']]
        total, matched = share[p['idExpansion']]
        if image is None and matched / total < WESTERN_GROUP:
            continue
        if image is None and (loose := loose_image(p["name"], kind, [], flat)):
            image = loose[0]
            loose_log.append(f'{p["idProduct"]}\tother\t{p["name"]}\t{loose[1]} ({loose[0]})\t{loose[2]:.2f}')
        other.append([p['idProduct'], kind, boosters, image, to_french(detail_of(p['name'], kind, None))])
    (CACHE / 'loose_image_matches.txt').write_text('\n'.join(loose_log), encoding='utf-8')

    for row in [r for rs in catalog.values() for r in rs] + other:
        row[3] = MANUAL_IMAGES.get(row[0], row[3])

    pokepedia_images = enrich_from_pokepedia(catalog, other, sealed, {norm(s['name']): s['id'] for s in reversed(sets)})

    rows = [r for rs in catalog.values() for r in rs]
    result = {
        'sets': catalog,
        'other': other,
        # {numéro Cardmarket: fichier Poképédia}, pour les produits sans photo TCGplayer.
        'pokepediaImages': {str(k): v for k, v in sorted(pokepedia_images.items())},
    }
    ecrire(pathlib.Path(sys.argv[1]) / 'sealed_catalog.json', json.dumps(result, ensure_ascii=False))
    print(f'{len(set_of_expansion)} extensions reliées, {len(group_of_set)} avec photos TCGplayer')
    print(f'{len(rows)} produits d\'extension, {sum(r[3] is not None for r in rows)} avec photo')
    print(f'{len(other)} produits hors extension, {sum(r[3] is not None for r in other)} avec photo')


if __name__ == '__main__':
    main()
