import fs from 'node:fs';
import path from 'node:path';

export const SOURCE = 'https://downloads.s3.cardmarket.com/productCatalog/priceGuide/price_guide_6.json';
/** Produits par paquet d'historique : une extension tient dans un ou deux paquets (ses numéros se suivent). */
export const SHARD = 200;
export const FIELDS = ['idProduct', 'trend', 'avg1', 'avg7', 'avg30', 'low', 'trend-holo', 'avg1-holo', 'avg7-holo', 'avg30-holo', 'low-holo'];
/** À changer quand estimates/ est refait : les applis relisent alors ces paquets. */
export const ESTIMATES = 1;
const SINGLES = 51, COINS = 1017;

/** 0 veut dire « pas de prix » chez Cardmarket. */
const cents = (v) => (v ? Math.round(v * 100) : null);

/** Refuse un fichier inconnu ou tronqué : rien ne doit être archivé. */
export function check(guide, { min = 50000 } = {}) {
  if (guide?.version !== 1) throw new Error(`Version inconnue : ${guide?.version}`);
  if (!/^\d{4}-\d{2}-\d{2}T/.test(guide.createdAt ?? '')) throw new Error(`Date illisible : ${guide.createdAt}`);
  if (!Array.isArray(guide.priceGuides) || guide.priceGuides.length < min) throw new Error(`Fichier trop court : ${guide.priceGuides?.length} lignes`);
  const priced = guide.priceGuides.filter((p) => p.trend > 0).length;
  if (priced < min / 2) throw new Error(`Trop peu de prix : ${priced}`);
}

/** Tendances du jour, en centimes : t = version classique, h = reverse. */
export function toDay(guide) {
  const t = {}, h = {};
  for (const p of guide.priceGuides) {
    if (p.idCategory === COINS) continue;
    if (cents(p.trend)) t[p.idProduct] = cents(p.trend);
    if (cents(p['trend-holo'])) h[p.idProduct] = cents(p['trend-holo']);
  }
  return { createdAt: guide.createdAt, t, h };
}

export function toLatest(guide, lastModified) {
  const rows = (keep) => guide.priceGuides.filter(keep).map((p) => FIELDS.map((f) => p[f] || null)).filter((r) => r.some((v, i) => i && v));
  return {
    createdAt: guide.createdAt,
    lastModified,
    fields: FIELDS,
    cards: rows((p) => p.idCategory === SINGLES),
    products: rows((p) => p.idCategory !== SINGLES && p.idCategory !== COINS),
  };
}

export const dayOf = (createdAt) => createdAt.slice(0, 10);
export const dayFile = (root, day) => path.join(root, 'days', day.slice(0, 4), `${day}.json`);

/** Vrai si le fichier a été écrit : le plus récent du même jour l'emporte. */
export function writeDay(root, data) {
  const file = dayFile(root, dayOf(data.createdAt));
  if (fs.existsSync(file) && JSON.parse(fs.readFileSync(file, 'utf8')).createdAt >= data.createdAt) return false;
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, JSON.stringify(data));
  return true;
}

export function listDays(root) {
  const dir = path.join(root, 'days');
  return fs.readdirSync(dir).flatMap((y) => fs.readdirSync(path.join(dir, y))).map((f) => f.slice(0, 10)).sort();
}

/** Construit le site : manifeste, prix du jour et historique par paquets de produits. */
export function buildSite(root, out) {
  const latest = JSON.parse(fs.readFileSync(path.join(root, 'latest.json'), 'utf8'));
  const days = listDays(root);
  const shards = new Map();
  days.forEach((day, i) => {
    const data = JSON.parse(fs.readFileSync(dayFile(root, day), 'utf8'));
    for (const kind of ['t', 'h']) {
      for (const [id, price] of Object.entries(data[kind])) {
        const key = Math.floor(id / SHARD);
        if (!shards.has(key)) shards.set(key, new Map());
        const products = shards.get(key);
        if (!products.has(id)) products.set(id, {});
        (products.get(id)[kind] ??= new Int32Array(days.length))[i] = price;
      }
    }
  });
  fs.rmSync(out, { recursive: true, force: true });
  fs.mkdirSync(path.join(out, 'history'), { recursive: true });
  for (const [key, products] of shards) {
    const p = {};
    for (const [id, series] of products) p[id] = Object.fromEntries(Object.entries(series).map(([k, v]) => [k, Array.from(v)]));
    fs.writeFileSync(path.join(out, 'history', `${key}.json`), JSON.stringify({ days, p }));
  }
  // Prix estimés d'avant l'archive (scripts/estimates.py), tels quels.
  const estimates = path.join(root, 'estimates');
  const estimated = fs.existsSync(estimates);
  if (estimated) fs.cpSync(estimates, path.join(out, 'estimates'), { recursive: true });
  // Catalogue des extensions (scripts/catalogue/), tel quel.
  const catalogue = path.join(root, 'catalogue');
  if (fs.existsSync(catalogue)) fs.cpSync(catalogue, path.join(out, 'catalogue'), { recursive: true });
  fs.writeFileSync(path.join(out, 'latest.json'), JSON.stringify(latest));
  fs.writeFileSync(
    path.join(out, 'manifest.json'),
    JSON.stringify({ version: 1, createdAt: latest.createdAt, lastModified: latest.lastModified, shard: SHARD, days, ...(estimated && { estimates: ESTIMATES }) }),
  );
  return { days: days.length, shards: shards.size };
}
