import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';

import { describe, expect, it } from 'vitest';

// O Vitest roda a partir de frontend/ (jsdom não expõe `import.meta.url` como file:).
const css = readFileSync(resolve(process.cwd(), 'src/styles/tokens.css'), 'utf8');

const AA_TEXT = 4.5;

function block(selector: string): Record<string, string> {
  const start = css.indexOf(selector);
  const open = css.indexOf('{', start);
  const close = css.indexOf('}', open);
  const tokens: Record<string, string> = {};
  for (const match of css.slice(open + 1, close).matchAll(/--([a-z0-9-]+):\s*(#[0-9a-fA-F]{6})/g)) {
    tokens[match[1] as string] = match[2] as string;
  }
  return tokens;
}

function luminance(hex: string): number {
  const channels = [1, 3, 5].map((i) => {
    const value = parseInt(hex.slice(i, i + 2), 16) / 255;
    return value <= 0.03928 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4;
  });
  return (
    0.2126 * (channels[0] as number) +
    0.7152 * (channels[1] as number) +
    0.0722 * (channels[2] as number)
  );
}

function contrast(a: string, b: string): number {
  const [light, dark] = [luminance(a), luminance(b)].sort((x, y) => y - x) as [number, number];
  return (light + 0.05) / (dark + 0.05);
}

const THEMES = { claro: ':root {', escuro: '.dark {' } as const;

describe.each(Object.entries(THEMES))('contraste AA no tema %s', (_name, selector) => {
  const light = block(':root {');
  const tokens = { ...light, ...block(selector) };
  const surfaces = ['bg', 'surface', 'surface-2'] as const;

  it.each(['text', 'muted', 'accent-fg', 'danger-fg', 'success-fg'])(
    '%s é legível em todas as superfícies',
    (token) => {
      for (const surface of surfaces) {
        const ratio = contrast(tokens[token] as string, tokens[surface] as string);
        expect(ratio, `${token} sobre ${surface}`).toBeGreaterThanOrEqual(AA_TEXT);
      }
    },
  );

  it('o texto dos botões é legível sobre o acento e sobre o perigo', () => {
    expect(
      contrast(tokens['on-accent'] as string, tokens['accent'] as string),
    ).toBeGreaterThanOrEqual(AA_TEXT);
    expect(
      contrast(tokens['on-danger'] as string, tokens['danger'] as string),
    ).toBeGreaterThanOrEqual(AA_TEXT);
  });
});
