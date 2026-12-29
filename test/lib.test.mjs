import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { ESTIMATES, buildSite, check, toDay, toLatest, writeDay } from '../scripts/lib.mjs';

const guide = (createdAt, trend) => ({
  version: 1,
  createdAt,
  priceGuides: [
    { idProduct: 401, idCategory: 51, trend, 'trend-holo': 0, low: 1 },
    { idProduct: 402, idCategory: 51, trend: 0.07, 'trend-holo': 0.29 },
    { idProduct: 900, idCategory: 52, trend: 36.42 },
    { idProduct: 901, idCategory: 1017, trend: 5 },
  ],
});

test('un fichier tronqué ou inconnu est refusé', () => {
  assert.throws(() => check(guide('2026-12-21T02:00:00+0100', 1)), /trop court/);
  assert.throws(() => check({ version: 2 }), /Version/);
  assert.throws(() => check({ version: 1, createdAt: 'x', priceGuides: [] }), /Date/);
  check(guide('2026-12-21T02:00:00+0100', 1), { min: 4 });
});

test('historique par paquet, aligné sur les jours, 0 sans prix', () => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'prix-'));
  const last = guide('2026-12-21T02:00:00+0100', 12.35);
  assert.equal(writeDay(root, toDay(guide('2026-12-19T02:00:00+0100', 10))), true);
  assert.equal(writeDay(root, toDay(last)), true);
  // Même jour : seul un fichier plus récent remplace.
  assert.equal(writeDay(root, toDay(guide('2026-12-21T01:00:00+0100', 99))), false);
  fs.writeFileSync(path.join(root, 'latest.json'), JSON.stringify(toLatest(last, 'Mon')));
  const out = path.join(root, '_site');
  buildSite(root, out);
  assert.equal('estimates' in JSON.parse(fs.readFileSync(path.join(out, 'manifest.json'), 'utf8')), false);
  // Prix estimés : recopiés tels quels et annoncés.
  fs.mkdirSync(path.join(root, 'estimates'));
  fs.writeFileSync(path.join(root, 'estimates', '2.json'), '{"days":["2026-09-03"],"p":{"401":{"t":[900]}}}');
  // Catalogue des extensions : fichiers publiés à côté des prix.
  fs.mkdirSync(path.join(root, 'catalogue'));
  fs.writeFileSync(path.join(root, 'catalogue', 'manifest.json'), '{"version":1}');
  assert.deepEqual(buildSite(root, out), { days: 2, shards: 2 });
  assert.equal(fs.readFileSync(path.join(out, 'catalogue', 'manifest.json'), 'utf8'), '{"version":1}');
  const read = (f) => JSON.parse(fs.readFileSync(path.join(out, f), 'utf8'));
  assert.deepEqual(read('history/2.json'), {
    days: ['2026-12-19', '2026-12-21'],
    p: { 401: { t: [1000, 1235] }, 402: { t: [7, 7], h: [29, 29] } },
  });
  assert.equal(read('manifest.json').estimates, ESTIMATES);
  assert.deepEqual(read('estimates/2.json').p, { 401: { t: [900] } });
  assert.deepEqual(read('manifest.json').days, ['2026-12-19', '2026-12-21']);
  const latest = read('latest.json');
  assert.equal(latest.cards.length, 2);
  assert.deepEqual(latest.products.map((r) => r.slice(0, 2)), [[900, 36.42]]);
  fs.rmSync(root, { recursive: true });
});
