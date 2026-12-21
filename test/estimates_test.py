import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent / 'scripts'))
from estimates import candidates, estimate, sealed, smooth  # noqa: E402

PAST = {'2026-08-13': 100, '2026-08-20': 900, '2026-08-27': 120, '2026-09-03': 120}
COMMON = ['2026-09-10', '2026-09-17', '2026-09-24', '2026-10-01']


class Estimates(unittest.TestCase):
    def test_recale_sur_cardmarket_et_sans_pic_isole(self):
        us = {**PAST, **dict.fromkeys(COMMON, 200)}
        # Cardmarket vaut 1,5 fois le prix américain ; le 17 manque, le 18 le remplace.
        cm = {'2026-09-09': 300, '2026-09-18': 300, '2026-09-24': 300, '2026-10-01': 300}
        self.assertEqual(
            estimate(us, cm, 200), {'2026-08-13': 150, '2026-08-20': 180, '2026-08-27': 180, '2026-09-03': 180}
        )

    def test_vrai_prix_ancien(self):
        days = ['2024-12-12', '2024-12-19', '2024-12-26', '2025-01-02', '2025-11-06']
        us = {**dict.fromkeys(days, 100), **dict.fromkeys(COMMON, 100)}
        cm = {'2026-09-10': 400, **dict.fromkeys(COMMON[1:], 400)}
        self.assertEqual(estimate(us, dict.fromkeys(cm, 200), 200, {'2024-12-25': 100})['2025-01-02'], 101)
        found = estimate(us, dict.fromkeys(cm, 200), 200, {'2024-12-25': 100})
        self.assertEqual([found[d] for d in days[:3]], [100, 100, 100])
        self.assertTrue(130 < found['2025-11-06'] < 160)
        # Sans rapport avec la suite : ignoré.
        self.assertEqual(estimate(us, dict.fromkeys(cm, 200), 200, {'2024-12-25': 5})['2025-01-02'], 200)

    def test_ecartes(self):
        us = {**PAST, **dict.fromkeys(COMMON, 200)}
        same = lambda v: dict.fromkeys(COMMON, v)
        self.assertEqual(estimate(us, same(150), 200), 'trop bon marché')
        self.assertEqual(estimate(us, {**same(300), COMMON[0]: 600}, 200), 'rapport instable')
        self.assertEqual(estimate(us, same(900), 200), 'niveaux trop différents')
        self.assertEqual(estimate(dict.fromkeys(COMMON, 200), same(300), 200), 'trop récent')
        self.assertEqual(estimate(PAST, same(300), 200), 'sans semaines communes')

    def test_smooth(self):
        self.assertEqual(smooth([1, 9, 2, 2]), [1, 2, 2, 2])

    def test_version_simple_avant_les_motifs(self):
        rows = [[1, 10, 'holo', 'cosmos', False, None, 'a'], [1, 11, 'normal', None, False, None, 'a'],
                [2, 12, 'reverse', 'pokeball', False, None, 'a']]
        found = candidates(rows)
        self.assertEqual(found[1, 't'][0][0], 11)
        self.assertEqual(found[2, 'h'][0][1][0], 'Holofoil')

    def test_photo_partagee(self):
        group = [[1, 'booster', 1, 50, ''], [2, 'booster', 1, 50, 'Dollar Tree'], [3, 'etb', 9, 51, 'Pikachu'],
                 [4, 'booster', 1, 52, ''], [5, 'booster', 1, 52, ''], [6, 'display', 36, None, '']]
        self.assertEqual(sorted(sealed({'sets': {'x': group}})), [(1, 't'), (3, 't')])


if __name__ == '__main__':
    unittest.main()
