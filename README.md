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

`days/` garde un fichier par jour. Certains jours manquent : Cardmarket n'a rien publié, ou aucune copie n'a été trouvée.

Avant le 21 décembre 2026, les relevés viennent de
[pokemon-price-data](https://github.com/ZyzyThePizi/pokemon-price-data) (licence MIT, voir `LICENSE-pokemon-price-data`)
et de copies du fichier d'origine sur [archive.org](https://web.archive.org/).
