// Gera src/generated/manual.json a partir de docs/manual/*.md (ADR-018, F0-T27).
// Valida o front matter (id, title, route, order) e monta o índice de busca offline.
import { readdirSync, readFileSync, writeFileSync, mkdirSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

import matter from 'gray-matter';
import MiniSearch from 'minisearch';

const here = dirname(fileURLToPath(import.meta.url));
const manualDir = resolve(here, '../../docs/manual');
const outFile = resolve(here, '../src/generated/manual.json');
const REQUIRED = ['id', 'title', 'route', 'order'];

function fail(message) {
  console.error(`build:manual: ${message}`);
  process.exit(1);
}

function plainText(markdown) {
  return markdown
    .replace(/```[\s\S]*?```/g, ' ')
    .replace(/[#*_`>[\]()!|-]/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}

const files = readdirSync(manualDir)
  .filter((name) => name.endsWith('.md'))
  .sort();
if (files.length === 0) fail(`nenhum capítulo em ${manualDir}`);

const chapters = files.map((name) => {
  const { data, content } = matter(readFileSync(join(manualDir, name), 'utf8'));
  for (const field of REQUIRED) {
    if (data[field] === undefined || data[field] === '') {
      fail(`${name}: falta o campo "${field}" no front matter`);
    }
  }
  return {
    id: String(data.id),
    title: String(data.title),
    route: String(data.route),
    order: Number(data.order),
    markdown: content.trim(),
  };
});

const ids = new Set();
for (const chapter of chapters) {
  if (ids.has(chapter.id)) fail(`id de capítulo duplicado: "${chapter.id}"`);
  ids.add(chapter.id);
}
chapters.sort((a, b) => a.order - b.order);

const index = new MiniSearch({
  fields: ['title', 'text'],
  storeFields: ['id', 'title', 'route'],
  searchOptions: { prefix: true, boost: { title: 2 } },
});
index.addAll(
  chapters.map((chapter) => ({
    id: chapter.id,
    title: chapter.title,
    text: plainText(chapter.markdown),
  })),
);

mkdirSync(dirname(outFile), { recursive: true });
writeFileSync(outFile, JSON.stringify({ chapters, searchIndex: index.toJSON() }));
console.log(`build:manual: ${String(chapters.length)} capítulos -> ${outFile}`);
