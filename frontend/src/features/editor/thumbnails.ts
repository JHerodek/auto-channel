// Miniaturas dos clipes (F3-T15a, passo 3). O servidor gera uma tira horizontal por clipe
// (`sprite`: `interval_s`, `w`, `h`, `count`); aqui só calculamos que fatia cada pedaço mostra.

export interface SpriteManifest {
  interval_s: number;
  w: number;
  h: number;
  count: number;
}

export interface ThumbTile {
  /** Deslocamento horizontal do bloco dentro do clipe, em px. */
  left: number;
  width: number;
  /** `background-position-x` (negativo) que mostra a miniatura certa. */
  offsetX: number;
}

/** Lê o manifesto devolvido pela API; `null` se faltar algum campo válido. */
export function parseSprite(raw: unknown): SpriteManifest | null {
  if (typeof raw !== 'object' || raw === null) return null;
  const record = raw as Record<string, unknown>;
  const { interval_s: interval, w, h, count } = record;
  if (
    typeof interval !== 'number' ||
    typeof w !== 'number' ||
    typeof h !== 'number' ||
    typeof count !== 'number' ||
    interval <= 0 ||
    w <= 0 ||
    h <= 0 ||
    count < 1
  ) {
    return null;
  }
  return { interval_s: interval, w, h, count };
}

/**
 * Blocos de miniatura para cobrir um clipe de `widthPx`, com altura `heightPx`. Cada bloco
 * mostra o quadro da fonte no instante correspondente (`inFrame` + posição no clipe).
 */
export function thumbTiles(
  sprite: SpriteManifest,
  options: { widthPx: number; heightPx: number; zoom: number; fps: number; inFrame: number },
): { tiles: ThumbTile[]; sheetWidth: number } {
  const thumbWidth = sprite.w / sprite.count;
  const scale = options.heightPx / sprite.h;
  const tileWidth = Math.max(1, Math.round(thumbWidth * scale));
  const sheetWidth = Math.round(sprite.w * scale);
  const tiles: ThumbTile[] = [];
  for (let left = 0; left < options.widthPx; left += tileWidth) {
    const seconds = (options.inFrame + left / options.zoom) / options.fps;
    const index = Math.min(sprite.count - 1, Math.max(0, Math.floor(seconds / sprite.interval_s)));
    tiles.push({
      left,
      width: Math.min(tileWidth, options.widthPx - left),
      offsetX: -index * tileWidth,
    });
  }
  return { tiles, sheetWidth };
}
