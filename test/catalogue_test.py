import copy
import hashlib
import json
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / 'scripts' / 'catalogue'))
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
