import { buildSite } from './lib.mjs';

console.log(buildSite('.', process.argv[2] ?? '_site'));
