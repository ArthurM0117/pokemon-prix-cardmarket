"""Publie les listes neuves si elles sont saines : fusion avec celles déjà publiées, contrôles, sommaire.

    python scripts/catalogue/publier.py <dossier des listes neuves> <dossier publié>

Écrit ce qui a changé sur la sortie standard, une ligne par liste ; rien si tout est pareil. Une liste refusée
arrête tout avant la moindre écriture.
"""

import datetime
import hashlib
import json
import pathlib
import sys

from commun import ecrire

NOMS = {
    'pokepedia_fr': 'scans français',
    'fallback_images': 'images de secours',
    'sealed_catalog': 'produits',
    'set_codes': 'codes',
    'release_dates': 'dates de sortie',
}

# Part minimale d'une liste à retrouver dans la suivante. Les scans peuvent baisser d'un coup : ceux d'une extension dont
# TCGdex vient de recevoir les images ne servent plus. Les images de secours, pareil : aucune limite.
MINIMUM = {'pokepedia_fr': 0.7, 'sealed_catalog': 0.9, 'set_codes': 0.95, 'release_dates': 0.95}

# Colonnes d'un produit : numéro, type, boosters, photo TCGplayer, nom anglais, nom français, boosters par extension.
BOOSTERS, PHOTO, NOM_FR, CONTENU = 2, 3, 5, 6


class Refus(Exception):
    """Liste illisible ou anormalement réduite."""


def _produits(catalogue):
    """{numéro: (extension ou None, ligne)}."""
    return {
        ligne[0]: (extension, ligne)
        for extension, lignes in [*catalogue['sets'].items(), (None, catalogue['other'])]
        for ligne in lignes
    }


def _taille(nom, liste):
    return len(_produits(liste) if nom == 'sealed_catalog' else liste)


def _entier(valeur):
    return type(valeur) is int


def _texte(valeur):
    return isinstance(valeur, str) and valeur != ''


def _date(valeur):
    try:
        return bool(datetime.date.fromisoformat(valeur))
    except (TypeError, ValueError):
        return False


def _produit_lisible(ligne):
    numero, genre, boosters, photo, detail, nom_fr, contenu = [*ligne, None, None][:7]
    return (
        len(ligne) in (5, 6, 7)
        and _entier(numero)
        and _texte(genre)
        and isinstance(detail, str)
        and (boosters is None or _entier(boosters))
        and (photo is None or _entier(photo))
        and (nom_fr is None or _texte(nom_fr))
        and (contenu is None or (isinstance(contenu, dict) and all(map(_entier, contenu.values()))))
    )


def _lisible(nom, liste):
    if nom == 'pokepedia_fr':
        return all(map(_texte, liste.values()))
    if nom == 'fallback_images':
        return all(map(_entier, liste['cards'].values())) and all(
            _texte(logo) and logo.startswith('pokepedia:') for logo in liste['logos'].values()
        )
    if nom == 'set_codes':
        return all(isinstance(ids, list) and ids and all(map(_texte, ids)) for ids in liste.values())
    if nom == 'release_dates':
        return all(map(_date, liste.values()))
    lignes = [ligne for lignes in [*liste['sets'].values(), liste['other']] for ligne in lignes]
    return all(map(_produit_lisible, lignes)) and all(map(_texte, liste['pokepediaImages'].values()))


def controler(anciennes, neuves):
    """Lève [Refus] si une des listes [neuves] est mal formée, ou trop courte à côté des [anciennes]."""
    for nom in NOMS:
        try:
            lisible = _lisible(nom, neuves[nom])
        except (AttributeError, KeyError, TypeError, ValueError):
            lisible = False
        if not lisible:
            raise Refus(f'{nom} : forme inattendue')
        avant, apres = _taille(nom, anciennes[nom]), _taille(nom, neuves[nom])
        if apres < avant * MINIMUM.get(nom, 0):
            raise Refus(f'{nom} : {apres} lignes au lieu de {avant}')


def _fusionner_produits(ancien, neuf):
    connus, trouves = _produits(ancien), _produits(neuf)

    def completer(extension, ligne):
        ligne = [*ligne, None, None][:7]
        if ligne[0] in connus:
            avant_extension, avant = connus[ligne[0]]
            avant = [*avant, None, None][:7]
            # Rangé depuis dans une seule extension : son ancien contenu mélangé n'a plus de sens.
            colonnes = [BOOSTERS, PHOTO, NOM_FR, *([CONTENU] if avant_extension == extension else [])]
            for colonne in colonnes:
                if ligne[colonne] is None:
                    ligne[colonne] = avant[colonne]
        while len(ligne) > 5 and ligne[-1] is None:
            ligne.pop()
        return ligne

    extensions = {e: [completer(e, ligne) for ligne in lignes] for e, lignes in neuf['sets'].items()}
    autres = [completer(None, ligne) for ligne in neuf['other']]
    for numero, (extension, ligne) in connus.items():
        if numero not in trouves:
            (autres if extension is None else extensions.setdefault(extension, [])).append(ligne)
    resultat = {'sets': extensions, 'other': autres}
    sans_photo = {str(numero) for numero, (_, ligne) in _produits(resultat).items() if ligne[PHOTO] is None}
    photos = {**ancien.get('pokepediaImages', {}), **neuf['pokepediaImages']}
    resultat['pokepediaImages'] = {n: f for n, f in sorted(photos.items()) if n in sans_photo}
    return resultat


def fusionner(anciennes, neuves):
    """Les listes [neuves], avec ce qu'elles ont perdu et que les [anciennes] savaient encore."""
    return {
        **neuves,
        'sealed_catalog': _fusionner_produits(anciennes['sealed_catalog'], neuves['sealed_catalog']),
        'release_dates': dict(sorted({**anciennes['release_dates'], **neuves['release_dates']}.items())),
    }


def _resume(nom, avant, apres):
    """« produits : +5, 2 modifiés »."""
    if nom == 'fallback_images':
        a = {**avant['cards'], **{f'logo {k}': v for k, v in avant['logos'].items()}}
        b = {**apres['cards'], **{f'logo {k}': v for k, v in apres['logos'].items()}}
    elif nom == 'sealed_catalog':
        a, b = _produits(avant), _produits(apres)
    else:
        a, b = avant, apres
    plus, moins = len(b.keys() - a.keys()), len(a.keys() - b.keys())
    modifies = sum(a[k] != b[k] for k in a.keys() & b.keys())
    parties = [f'+{plus}'] * bool(plus) + [f'−{moins}'] * bool(moins)
    parties += [f'{modifies} modifié{"s" * (modifies > 1)}'] * bool(modifies)
    return f'{NOMS[nom]} : {", ".join(parties) or "autre ordre"}'


def texte_de(nom, liste):
    """Une ligne par entrée : l'historique du dépôt montre ce qui change."""
    if nom != 'sealed_catalog':
        return json.dumps(liste, ensure_ascii=False, indent=0) + '\n'

    def lignes(produits):
        return '[' + ',\n'.join(json.dumps(p, ensure_ascii=False, separators=(',', ':')) for p in produits) + ']'

    extensions = ',\n'.join(f'{json.dumps(e)}:{lignes(p)}' for e, p in liste['sets'].items())
    photos = json.dumps(liste['pokepediaImages'], ensure_ascii=False, indent=0)
    return f'{{"sets":{{{extensions}}},\n"other":{lignes(liste["other"])},\n"pokepediaImages":{photos}}}\n'


def publier(neuf, publie, date):
    """Contrôle les listes du dossier [neuf] et les écrit dans [publie], avec leur sommaire. Renvoie ce qui a changé."""

    def lire(dossier):
        return {nom: json.loads((dossier / f'{nom}.json').read_text(encoding='utf-8')) for nom in NOMS}

    anciennes, neuves = lire(publie), lire(neuf)
    controler(anciennes, neuves)
    listes = fusionner(anciennes, neuves)
    changes = [_resume(nom, anciennes[nom], listes[nom]) for nom in NOMS if listes[nom] != anciennes[nom]]
    sommaire = publie / 'manifest.json'
    if not changes and sommaire.exists():
        return []
    fichiers = {}
    for nom, liste in listes.items():
        texte = texte_de(nom, liste)
        if json.loads(texte) != liste:
            raise Refus(f'{nom} : mal écrit')
        ecrire(publie / f'{nom}.json', texte)
        octets = texte.encode('utf-8')
        fichiers[f'{nom}.json'] = {'sha256': hashlib.sha256(octets).hexdigest(), 'size': len(octets)}
    ecrire(sommaire, json.dumps({'version': 1, 'date': date, 'files': fichiers}, indent=1) + '\n')
    return changes or ['première publication']


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    maintenant = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    try:
        for change in publier(pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2]), maintenant):
            print(change)
    except Refus as refus:
        sys.exit(f'Rien n\'est publié. {refus}')
