import copy
import hashlib
import json
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / 'scripts' / 'catalogue'))
import produits  # noqa: E402
from logos import meilleur_logo  # noqa: E402
from publier import Refus, controler, fusionner, publier  # noqa: E402

LISTES = {
    'pokepedia_fr': {f'me06-{i:03}': f'Carte_{i}.png' for i in range(100)},
    'fallback_images': {'cards': {'mep-001': 12}, 'logos': {'me06': 'pokepedia:Logo.png'}},
    'sealed_catalog': {
        'sets': {'me06': [[i, 'box', 4, i + 1000, 'Coffret'] for i in range(1, 50)]},
        'other': [[100, 'tin', 5, 7, 'Mega Lucario ex Figure', 'Collection Méga-Lucario-ex', {'sv06': 2, 'me01': 3}]],
        'pokepediaImages': {},
    },
    'set_codes': {f'C{i}': [f's{i}'] for i in range(100)},
    'release_dates': {f's{i}': '2026-11-06' for i in range(100)},
}


def listes(**changes):
    return {**copy.deepcopy(LISTES), **changes}


class Fusion(unittest.TestCase):
    def test_un_produit_garde_ce_que_la_nouvelle_liste_a_perdu(self):
        neuf = listes()
        neuf['sealed_catalog']['other'] = [[100, 'tin', None, None, 'Mega Lucario ex Figure']]
        self.assertEqual(fusionner(LISTES, neuf)['sealed_catalog']['other'], LISTES['sealed_catalog']['other'])

    def test_une_nouvelle_valeur_remplace_l_ancienne(self):
        neuf = listes()
        neuf['sealed_catalog']['other'] = [[100, 'tin', 6, 8, 'Mega Lucario ex Figure', 'Autre nom']]
        self.assertEqual(
            fusionner(LISTES, neuf)['sealed_catalog']['other'],
            [[100, 'tin', 6, 8, 'Mega Lucario ex Figure', 'Autre nom', {'sv06': 2, 'me01': 3}]],
        )

    def test_un_produit_disparu_reste_a_sa_place(self):
        neuf = listes()
        neuf['sealed_catalog']['sets']['me06'].pop(0)
        neuf['sealed_catalog']['other'] = []
        produits = fusionner(LISTES, neuf)['sealed_catalog']
        self.assertEqual(produits['sets']['me06'][-1], [1, 'box', 4, 1001, 'Coffret'])
        self.assertEqual([r[0] for r in produits['other']], [100])

    def test_un_produit_range_dans_son_extension_n_a_plus_de_contenu_melange(self):
        neuf = listes()
        neuf['sealed_catalog']['other'] = []
        neuf['sealed_catalog']['sets']['me01'] = [[100, 'tin', 5, 7, 'Mega Lucario ex Figure']]
        produits = fusionner(LISTES, neuf)['sealed_catalog']
        self.assertEqual(produits['other'], [])
        self.assertEqual(
            produits['sets']['me01'], [[100, 'tin', 5, 7, 'Mega Lucario ex Figure', 'Collection Méga-Lucario-ex']]
        )

    def test_photo_poképédia_gardee_seulement_sans_photo_tcgplayer(self):
        ancien = listes()
        ancien['sealed_catalog']['other'] = [[100, 'tin', 5, None, 'A'], [101, 'tin', 5, None, 'B']]
        ancien['sealed_catalog']['pokepediaImages'] = {'100': 'A.png', '101': 'B.png'}
        neuf = copy.deepcopy(ancien)
        neuf['sealed_catalog']['other'][1][3] = 55
        neuf['sealed_catalog']['pokepediaImages'] = {}
        self.assertEqual(fusionner(ancien, neuf)['sealed_catalog']['pokepediaImages'], {'100': 'A.png'})

    def test_une_date_connue_reste(self):
        neuf = listes()
        del neuf['release_dates']['s3']
        neuf['release_dates']['s200'] = '2027-01-15'
        dates = fusionner(LISTES, neuf)['release_dates']
        self.assertEqual((dates['s3'], dates['s200']), ('2026-11-06', '2027-01-15'))


class Controles(unittest.TestCase):
    def refuse(self, neuf, texte):
        with self.assertRaisesRegex(Refus, texte):
            controler(LISTES, neuf)

    def test_les_memes_listes_passent(self):
        controler(LISTES, listes())

    def test_une_liste_anormalement_reduite_est_refusee(self):
        for nom, reste in [('pokepedia_fr', 69), ('set_codes', 94), ('release_dates', 94)]:
            self.refuse(listes(**{nom: dict(list(LISTES[nom].items())[:reste])}), nom)
        neuf = listes()
        neuf['sealed_catalog']['sets']['me06'] = neuf['sealed_catalog']['sets']['me06'][:40]
        self.refuse(neuf, 'sealed_catalog')

    def test_des_scans_devenus_inutiles_passent(self):
        controler(LISTES, listes(pokepedia_fr=dict(list(LISTES['pokepedia_fr'].items())[:71])))

    def test_une_valeur_d_un_autre_type_est_refusee(self):
        self.refuse(listes(pokepedia_fr={**LISTES['pokepedia_fr'], 'me06-001': None}), 'pokepedia_fr')
        self.refuse(listes(set_codes={**LISTES['set_codes'], 'C1': 's1'}), 'set_codes')
        self.refuse(listes(release_dates={**LISTES['release_dates'], 's1': 'bientôt'}), 'release_dates')
        self.refuse(listes(fallback_images={'cards': {'a': '12'}, 'logos': {}}), 'fallback_images')
        neuf = listes()
        neuf['sealed_catalog']['other'][0][2] = 'cinq'
        self.refuse(neuf, 'sealed_catalog')


class Publication(unittest.TestCase):
    def setUp(self):
        self.dossier = tempfile.TemporaryDirectory()
        racine = pathlib.Path(self.dossier.name)
        self.neuf, self.publie = racine / 'neuf', racine / 'catalogue'
        for d in (self.neuf, self.publie):
            d.mkdir()
            self.ecrire(d, LISTES)

    def tearDown(self):
        self.dossier.cleanup()

    @staticmethod
    def ecrire(dossier, contenu):
        for nom, liste in contenu.items():
            (dossier / f'{nom}.json').write_text(json.dumps(liste, ensure_ascii=False), encoding='utf-8')

    def sommaire(self):
        return json.loads((self.publie / 'manifest.json').read_text(encoding='utf-8'))

    def test_sommaire_avec_l_empreinte_exacte_des_fichiers(self):
        publier(self.neuf, self.publie, '2026-12-30T03:47:00Z')
        sommaire = self.sommaire()
        self.assertEqual((sommaire['version'], sommaire['date']), (1, '2026-12-30T03:47:00Z'))
        self.assertEqual(set(sommaire['files']), {f'{nom}.json' for nom in LISTES})
        for nom, fiche in sommaire['files'].items():
            octets = (self.publie / nom).read_bytes()
            self.assertEqual(fiche, {'sha256': hashlib.sha256(octets).hexdigest(), 'size': len(octets)})

    def test_rien_de_change_rien_de_publie(self):
        self.assertTrue(publier(self.neuf, self.publie, '2026-12-30T03:47:00Z'))
        self.assertEqual(publier(self.neuf, self.publie, '2026-12-31T03:47:00Z'), [])
        self.assertEqual(self.sommaire()['date'], '2026-12-30T03:47:00Z')

    def test_changement_resume_et_seule_son_empreinte_change(self):
        publier(self.neuf, self.publie, '2026-12-30T03:47:00Z')
        avant = self.sommaire()['files']
        self.ecrire(self.neuf, {'pokepedia_fr': {**LISTES['pokepedia_fr'], 'me07-001': 'Carte_Neuve.png'}})
        self.assertEqual(publier(self.neuf, self.publie, '2026-12-31T03:47:00Z'), ['scans français : +1'])
        apres = self.sommaire()
        self.assertEqual(apres['date'], '2026-12-31T03:47:00Z')
        self.assertEqual([n for n in avant if avant[n] != apres['files'][n]], ['pokepedia_fr.json'])

    def test_une_liste_refusee_ne_touche_a_rien(self):
        publier(self.neuf, self.publie, '2026-12-30T03:47:00Z')
        avant = {f.name: f.read_bytes() for f in self.publie.iterdir()}
        self.ecrire(self.neuf, {'set_codes': {}, 'release_dates': {**LISTES['release_dates'], 's300': '2027-02-01'}})
        with self.assertRaises(Refus):
            publier(self.neuf, self.publie, '2026-12-31T03:47:00Z')
        self.assertEqual({f.name: f.read_bytes() for f in self.publie.iterdir()}, avant)


class Produits(unittest.TestCase):
    def test_une_collection_autocollant_est_un_tripack(self):
        nom = 'Ascended Heroes: Charmander Tech Sticker Collection'
        self.assertEqual(produits.classify(nom, 1083, True), ('tripack', 3))
        self.assertEqual(produits.detail_of(nom, 'tripack', 'Ascended Heroes'), 'Charmander (autocollants)')
        # Poképédia et TCGplayer la nomment dans un autre ordre : même type, pour la retrouver.
        self.assertEqual(
            produits.pokepedia_kind('Mega Evolution Ascended Heroes Tech Sticker Collection Charmander'), 'tripack'
        )

    def test_un_lot_de_collections_autocollant_n_est_pas_un_tripack(self):
        for nom in ('Ascended Heroes: Tech Sticker Collection Display', 'Paldean Fates Tech Sticker Collection Case'):
            self.assertEqual(produits.classify(nom, 1083, True), ('case', None))

    def enrichir(self, vendus, lignes, fiches):
        """Produits d'une extension (me02.5) après lecture des [fiches] de Poképédia : (lignes, photos)."""
        catalogue = {'me02.5': lignes}
        with mock.patch.object(produits, 'pokepedia_pages', lambda: fiches):
            photos = produits.enrich_from_pokepedia(
                catalogue, [], vendus, {'mega evolution heros transcendants': 'me02.5'}
            )
        return catalogue['me02.5'], photos

    def test_un_duopack_relie_a_la_main_prend_la_photo_de_sa_fiche(self):
        # Cardmarket nomme la carte promo, Poképédia la Championne d'Arène : les noms seuls ne suffisent pas.
        nom = "Ascended Heroes: Erika's Tangela 2-Pack Blister"
        fiche = """{{Infobox Produit JCC
| nom=Collection Méga-Évolution Héros Transcendants Erika
| image=[[Fichier:Erika.png|250px]]
| nomen=Mega Evolution Ascended Heroes Collection Erika
| extension=Méga-Évolution Héros Transcendants
| nombre de boosters=2
}}"""
        lignes, photos = self.enrichir(
            [{'idProduct': 864105, 'name': nom, 'dateAdded': '2025-12-20 00:02:12'}],
            [[864105, 'blister', 2, None, "Erika's Saquedeneu 2-Pack Blister"]],
            {'Collection Méga-Évolution Héros Transcendants Erika': fiche},
        )
        self.assertEqual(
            lignes, [[864105, 'blister', 2, None, "Erika's Saquedeneu 2-Pack Blister", "Duopack Saquedeneu d'Erika"]]
        )
        self.assertEqual(photos, {864105: 'Erika.png'})

    def test_les_deux_versions_d_un_duopack_ont_chacune_leur_nom_et_la_photo(self):
        # Cardmarket sépare deux versions que Poképédia décrit sur une seule fiche.
        fiche = """{{Infobox Produit JCC
| nom=Duopack Raikou
| image=[[Fichier:Duopack Raikou.png|250px]]
| nomen=Raikou Two Pack Blister
| nombre de boosters=2
}}"""
        versions = [
            {'idProduct': n, 'name': f'Mega Evolution Products: Raikou 2-Pack Blister Version {v}'}
            for n, v in ((867795, 1), (867796, 2))
        ]
        lignes, photos = self.enrichir(
            versions, [[p['idProduct'], 'blister', 2, None, p['name']] for p in versions], {'Duopack Raikou': fiche}
        )
        self.assertEqual([ligne[5] for ligne in lignes], ['Duopack Raikou (version 1)', 'Duopack Raikou (version 2)'])
        self.assertEqual(photos, {867795: 'Duopack Raikou.png', 867796: 'Duopack Raikou.png'})

    def test_une_fiche_reliee_a_la_main_peut_disparaitre(self):
        nom = "Ascended Heroes: Erika's Tangela 2-Pack Blister"
        ligne = [864105, 'blister', 2, None, "Erika's Saquedeneu 2-Pack Blister"]
        lignes, photos = self.enrichir([{'idProduct': 864105, 'name': nom}], [list(ligne)], {})
        self.assertEqual((lignes, photos), ([ligne], {}))

    def test_une_fiche_sans_nom_anglais_sert_si_elle_est_reliee_a_la_main(self):
        fiche = """{{Infobox Produit JCC
| nom=Duopack Tokopiyon
| image=[[Fichier:Duopack Tokopiyon.png|250px]]
| nomen=
| nombre de boosters=2
}}"""
        lignes, photos = self.enrichir(
            [{'idProduct': 841987, 'name': 'Tapu Lele Enhanced 2-Pack Blister', 'dateAdded': '2025-08-08 18:47:37'}],
            [[841987, 'blister', 2, None, 'Tokopiyon Enhanced 2-Pack Blister']],
            {'Duopack Tokopiyon': fiche},
        )
        self.assertEqual(lignes[0][5:], ['Duopack Tokopiyon'])
        self.assertEqual(photos, {841987: 'Duopack Tokopiyon.png'})


class Logos(unittest.TestCase):
    FICHIERS = [
        'Logo_Méga-Évolution_Règne_Delta_JCC.png',
        'Logo_Écarlate_et_Violet_JCC.png',
        'Logo_Écarlate_et_Violet_Évolutions_Prismatiques_JCC.png',
        'Logo_XY_Évolutions_JCC.png',
    ]

    def test_nom_de_l_extension_en_entier_dans_le_fichier(self):
        self.assertEqual(meilleur_logo('Règne Delta', 'Méga-Évolution', self.FICHIERS), self.FICHIERS[0])
        self.assertEqual(meilleur_logo('Évolutions Prismatiques', 'Écarlate et Violet', self.FICHIERS), self.FICHIERS[2])

    def test_la_serie_departage(self):
        self.assertEqual(meilleur_logo('Évolutions', 'XY', self.FICHIERS), self.FICHIERS[3])

    def test_rien_plutot_qu_un_logo_douteux(self):
        self.assertIsNone(meilleur_logo('Flammes Obsidiennes', 'Écarlate et Violet', self.FICHIERS))
        self.assertIsNone(meilleur_logo('', 'XY', self.FICHIERS))


if __name__ == '__main__':
    unittest.main()
