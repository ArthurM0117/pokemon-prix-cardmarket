// Relevé : télécharge le fichier public de Cardmarket s'il a changé, puis archive les tendances du jour.
// latest.json n'est pas gardé dans git (il le ferait grossir) ; FORCE=1 le refait même sans nouveau fichier.
import fs from 'node:fs';
import { SOURCE, check, toDay, toLatest, writeDay } from './lib.mjs';

const known = fs.existsSync('state.json') ? JSON.parse(fs.readFileSync('state.json', 'utf8')) : null;
const response = await fetch(SOURCE, {
  headers: known?.lastModified && !process.env.FORCE ? { 'If-Modified-Since': known.lastModified } : {},
  signal: AbortSignal.timeout(180000),
});
if (response.status === 304) {
  console.log('Rien de nouveau');
} else {
  if (!response.ok) throw new Error(`Cardmarket répond ${response.status}`);
  const guide = await response.json();
  check(guide);
  if (known && guide.createdAt < known.createdAt) throw new Error(`Fichier plus ancien que l'archive : ${guide.createdAt}`);
  writeDay('.', toDay(guide));
  const lastModified = response.headers.get('last-modified');
  fs.writeFileSync('latest.json', JSON.stringify(toLatest(guide, lastModified)));
  fs.writeFileSync('state.json', `${JSON.stringify({ createdAt: guide.createdAt, lastModified })}\n`);
  console.log(`Prix du ${guide.createdAt}`);
}
