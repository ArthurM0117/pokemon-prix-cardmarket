"""Logos français de Poképédia pour les extensions sans logo chez TCGdex."""

from commun import simplifier

# Ceux que le nom ne suffit pas à trouver, ou déjà vérifiés à la main. Les sous-extensions (Galerie de dresseurs,
# Collection Classique…) prennent le logo de leur extension.
CONNUS = {
    '30th': 'Logo_30e_Anniversaire_JCC.png',
    '30th-c': 'Logo_30e_Anniversaire_JCC.png',
    'me06': 'Logo_Méga-Évolution_Règne_Delta_JCC.png',
    'cel25cc': 'Logo_Célébrations_JCC.png',
    'exu': 'Logo_EX_Forces_Cachées_JCC.png',
    'sma': 'Logo_Destinées_Occultes_JCC.png',
    'swsh4.5sv': 'Logo_Destinées_Radieuses_JCC.png',
    'swsh9tg': 'Logo_Épée_et_Bouclier_Stars_Étincelantes_JCC.png',
    'swsh10tg': 'Logo_Épée_et_Bouclier_Astres_Radieux_JCC.png',
    'swsh11tg': 'Logo_Épée_et_Bouclier_Origine_Perdue_JCC.png',
    'swsh12tg': 'Logo_Épée_et_Bouclier_Tempête_Argentée_JCC.png',
    'swsh12.5gg': 'Logo_Zénith_Suprême_JCC.png',
    '2011bw': "Logo_Collection_McDonald's_2011_JCC.png",
    '2012bw': "Logo_Collection_McDonald's_2012_JCC.png",
    '2013bw': "Logo_Collection_McDonald's_2013_JCC.png",
    '2014xy': "Logo_Collection_McDonald's_2014_JCC.png",
    '2015xy': "Logo_Collection_McDonald's_2015_JCC.png",
    '2016xy': "Logo_Collection_McDonald's_2016_JCC.png",
    '2017sm': "Logo_Collection_McDonald's_2017_JCC.png",
    '2018sm-fr': "Logo_Collection_McDonald's_2018_(France)_JCC.png",
    '2019sm-fr': "Logo_Collection_McDonald's_2019_(France)_JCC.png",
    '2021swsh': "Logo_Collection_McDonald's_2021_JCC.png",
    '2024sv': "Logo_Collection_McDonald's_2024_JCC.png",
}

MOTS_VIDES = {'et', 'de', 'la', 'le', 'les', 'des', 'du', 'd', 'l', 'logo', 'jcc', 'png'}


def _mots(texte):
    return set(simplifier(texte).split()) - MOTS_VIDES


def meilleur_logo(extension, serie, fichiers):
    """Fichier de [fichiers] dont le nom contient tous les mots de l'[extension], le plus proche de « série extension » ;
    None s'il n'y en a pas, ou s'il lui reste des mots étrangers aux deux (logo d'une autre extension)."""
    nom = _mots(extension)
    complet = nom | _mots(serie)
    candidats = [f for f in fichiers if nom and nom <= _mots(f) <= complet]
    return max(candidats, key=lambda f: (len(_mots(f)), -len(f), f), default=None)
