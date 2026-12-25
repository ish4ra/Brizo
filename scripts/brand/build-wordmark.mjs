#!/usr/bin/env node
// Outline the wordmark for the browser: docs/BRAND_GUIDELINES.md, "Wordmark".
//
//   node build-wordmark.mjs           write engine/gecko/branding/wordmark.json
//   node build-wordmark.mjs --check   fail if that file is not up to date
//
// engine/gecko/apply-branding.py puts the outline into the About window and the New Tab page. The
// build itself needs no font and no Node.
import fs from 'node:fs';
import path from 'node:path';
import { REPO, fmt, textPath } from './lib.mjs';

const OUT = path.join(REPO, 'engine/gecko/branding/wordmark.json');
const HEIGHT = 99; // of the drawing; the letters are centred in it
const CAPITALS = 72;
const text = JSON.parse(fs.readFileSync(path.join(REPO, 'engine/gecko/brand.json'), 'utf8')).app_name;

const size = (CAPITALS / textPath(text, { weight: 600, size: 100 }).capHeight) * 100;
const outline = textPath(text, { weight: 600, size, tracking: -size * 0.015 });
const json = `${JSON.stringify({
  text,
  font: 'Inter SemiBold (SIL Open Font License 1.1), -1.5 % tracking',
  width: Number(fmt(outline.width)),
  height: HEIGHT,
  baseline: (HEIGHT + CAPITALS) / 2,
  path: outline.d,
}, null, 2)}\n`;

if (process.argv.includes('--check')) {
  if (!fs.existsSync(OUT) || fs.readFileSync(OUT, 'utf8') !== json) {
    console.error(`${path.relative(REPO, OUT)} is not up to date. Run: npm run build:wordmark`);
    process.exit(1);
  }
} else {
  fs.writeFileSync(OUT, json);
  console.log(`${path.relative(REPO, OUT)}: "${text}", ${fmt(outline.width)} x ${HEIGHT}`);
}
