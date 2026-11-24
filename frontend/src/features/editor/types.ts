// Documento da timeline como o servidor devolve (F3-T11a). Quadros inteiros; clipes são magnéticos.

export interface TimelineClip {
  id: string;
  asset_id: string;
  scene_id: string;
  start_frame: number;
  frame_count: number;
  volume: number;
}

export type TextPreset = 'title' | 'lower_third' | 'caption_top';

export interface TimelineText {
  id: string;
  start_frame: number;
  frame_count: number;
  text: string;
  preset: TextPreset;
}

export interface TimelineTransition {
  from_clip: string;
  to_clip: string;
  kind: string;
  frame_count: number;
}

export interface TimelineDoc {
  fps: number;
  clips: TimelineClip[];
  texts: TimelineText[];
  transitions: TimelineTransition[];
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function asNumber(value: unknown, fallback: number): number {
  return typeof value === 'number' && Number.isFinite(value) ? value : fallback;
}

function asString(value: unknown): string {
  return typeof value === 'string' ? value : '';
}

/** Lê o documento devolvido pela API. Campos ausentes ou de tipo errado viram valores seguros. */
export function parseDoc(raw: unknown): TimelineDoc {
  const record = isRecord(raw) ? raw : {};
  const list = (key: string): Record<string, unknown>[] =>
    Array.isArray(record[key]) ? (record[key] as unknown[]).filter(isRecord) : [];
  return {
    fps: asNumber(record.fps, 30),
    clips: list('clips').map((clip) => ({
      id: asString(clip.id),
      asset_id: asString(clip.asset_id),
      scene_id: asString(clip.scene_id),
      start_frame: asNumber(clip.start_frame, 0),
      frame_count: asNumber(clip.frame_count, 0),
      volume: asNumber(clip.volume, 1),
    })),
    texts: list('texts').map((text) => ({
      id: asString(text.id),
      start_frame: asNumber(text.start_frame, 0),
      frame_count: asNumber(text.frame_count, 0),
      text: asString(text.text),
      preset: (['title', 'lower_third', 'caption_top'] as const).includes(text.preset as TextPreset)
        ? (text.preset as TextPreset)
        : 'title',
    })),
    transitions: list('transitions').map((transition) => ({
      from_clip: asString(transition.from_clip),
      to_clip: asString(transition.to_clip),
      kind: asString(transition.kind),
      frame_count: asNumber(transition.frame_count, 0),
    })),
  };
}

/** Quadro em que o clipe termina (exclusivo). */
export function clipEnd(clip: TimelineClip): number {
  return clip.start_frame + clip.frame_count;
}

export function totalFrames(doc: TimelineDoc): number {
  return doc.clips.reduce((sum, clip) => sum + clip.frame_count, 0);
}

/** Clipe que contém o quadro (início incluído, fim excluído), ou `undefined`. */
export function clipAtFrame(doc: TimelineDoc, frame: number): TimelineClip | undefined {
  return doc.clips.find((clip) => frame >= clip.start_frame && frame < clipEnd(clip));
}
