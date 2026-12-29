"""Ce que partagent les scripts du catalogue : lecture des adresses publiques, comparaison des noms."""

import json
import re
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

AGENT = 'catalog-builder/1.0'
TCGDEX = 'https://api.tcgdex.net/v2'
POKEPEDIA = 'https://www.pokepedia.fr/api.php'


def lire(url):
    """Texte de [url], None si elle n'existe pas (404). Toute autre erreur, après trois essais, arrête le script : une
    liste incomplète ne doit pas être prise pour une bonne."""
    demande = urllib.request.Request(url, headers={'User-Agent': AGENT})
    for essai in range(3):
        try:
            with urllib.request.urlopen(demande, timeout=60) as reponse:
                return reponse.read().decode('utf-8')
        except urllib.error.HTTPError as erreur:
            if erreur.code == 404:
                return None
            if essai == 2:
                raise
        except (OSError, UnicodeDecodeError):
            if essai == 2:
                raise
        time.sleep(3 * (essai + 1))


def lire_json(url):
    texte = lire(url)
    return None if texte is None else json.loads(texte)


def exiger(url):
    """JSON de [url], qui doit exister."""
    donnees = lire_json(url)
    if donnees is None:
        raise RuntimeError(f'Adresse introuvable : {url}')
    return donnees


def pokepedia(**parametres):
    """Réponse de l'API de Poképédia (MediaWiki)."""
    return exiger(f'{POKEPEDIA}?{urllib.parse.urlencode({**parametres, "format": "json"})}')


def fichiers_pokepedia(prefixe):
    """Noms des fichiers de Poképédia qui commencent par [prefixe], avec une pause entre les pages."""
    noms, suite = [], {}
    while True:
        donnees = pokepedia(action='query', list='allimages', aiprefix=prefixe, ailimit=500, **suite)
        noms += [image['name'] for image in donnees['query']['allimages']]
        if 'continue' not in donnees:
            return noms
        suite = {'aicontinue': donnees['continue']['aicontinue']}
        time.sleep(0.5)


def simplifier(texte):
    """« Méga-Évolution » → « mega evolution »."""
    texte = unicodedata.normalize('NFKD', texte.replace('œ', 'oe').replace('Œ', 'OE'))
    return re.sub(r'[^a-z0-9]+', ' ', texte.encode('ascii', 'ignore').decode().lower()).strip()


def ecrire(chemin, texte):
    """Mêmes octets sur tous les systèmes : l'empreinte publiée en dépend."""
    with open(chemin, 'w', encoding='utf-8', newline='\n') as fichier:
        fichier.write(texte)
