# Historique quotidien des prix Pokémon de Cardmarket

Chaque nuit, un robot GitHub Actions lit le
[fichier public des prix](https://downloads.s3.cardmarket.com/productCatalog/priceGuide/price_guide_6.json) de
Cardmarket et garde la tendance de chaque produit. Projet personnel, sans lien avec Cardmarket.

Les prix mélangent **toutes les langues et tous les états** des cartes.

| Adresse (GitHub Pages) | Contenu |
|---|---|
| `manifest.json` | date du dernier fichier, jours archivés, taille des paquets |
| `latest.json` | tous les chiffres du jour, en euros (`fields` donne l'ordre) |
| `history/<idProduct ÷ 200, arrondi en dessous>.json` | tendance de chaque jour, en centimes ; `t` : version classique, `h` : reverse ; 0 : pas de prix |
| `estimates/<même numéro>.json` | prix **estimés** avant le 9 septembre 2026, un par semaine, même format |

`estimates/` n'est pas un relevé : c'est la tendance du marché américain (TCGplayer, archives de
[TCGCSV](https://tcgcsv.com/)), convertie en euros et recalée sur Cardmarket, d'après l'archive et deux fichiers plus anciens
gardés par archive.org (30 décembre 2024 et 17 juin 2026). Cartes à 2 € et plus et produits scellés. En cachant le fichier de
2024 au calcul, l'écart médian ce jour-là est de 24 % pour les produits et de 48 % pour les cartes. Numéros reliés grâce à
[TCGdex](https://github.com/tcgdex/cards-database) (MIT). Fabriqué une fois par `scripts/estimates.py`.

`days/` garde un fichier par jour. Certains jours manquent : Cardmarket n'a rien publié, ou aucune copie n'a été trouvée.

Avant le 21 décembre 2026, les relevés viennent de
[pokemon-price-data](https://github.com/ZyzyThePizi/pokemon-price-data) (licence MIT, voir `LICENSE-pokemon-price-data`)
et de copies du fichier d'origine sur [archive.org](https://web.archive.org/).

## Catalogue des extensions

Chaque nuit aussi, `scripts/catalogue/` refait cinq listes pour les cartes et produits français, publiées dans
`catalogue/` seulement si elles ont changé :

| Fichier | Contenu |
|---|---|
| `manifest.json` | date de la dernière publication, empreinte SHA-256 et taille de chaque fichier |
| `pokepedia_fr.json` | carte (numéro TCGdex) → scan français sur Poképédia, quand TCGdex n'en a pas |
| `fallback_images.json` | `cards` : photo TCGplayer des cartes sans image ; `logos` : logo d'extension sur Poképédia |
| `sealed_catalog.json` | produits scellés : numéro Cardmarket, type, boosters, photo TCGplayer, nom anglais, nom français, boosters par extension |
| `set_codes.json` | code imprimé sur les cartes → extensions |
| `release_dates.json` | date de sortie de chaque extension |

Une liste illisible ou anormalement réduite n'est jamais publiée : les précédentes restent en ligne. Ce qu'une source ne
donne plus (nom français, photo, nombre de boosters) est gardé.

Sources : [TCGdex](https://tcgdex.dev/) (MIT), [Poképédia](https://www.pokepedia.fr/) (CC BY-NC-SA, liens seulement :
aucune image n'est copiée ici), [TCGCSV](https://tcgcsv.com/), [PokéAPI](https://pokeapi.co/) et la liste publique des
produits de Cardmarket. À la main : `python scripts/catalogue/scans.py <dossier>`, puis les autres, et
`python scripts/catalogue/publier.py <dossier> catalogue`.
