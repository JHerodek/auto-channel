// Documento da timeline como o servidor devolve (F3-T11a). Quadros inteiros; clipes são magnéticos.

export interface TimelineClip {
  id: string;
  asset_id: string;
  scene_id: string;
  start_frame: number;
  frame_count: number;
  volume: number;
  /** Ponto de entrada na fonte, em quadros (0 se o servidor não informar). */
  in_frame: number;
  /** Quadros da fonte; `null` quando desconhecido (sem limite no cliente). */
  source_frames: number | null;
  /** A fonte repete ao acabar (clipe mais curto que a cena): o fim não tem limite. */
  loop: boolean;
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

export interface TimelineAudio {
  master_asset_id: string;
  music_volume: number;
  duck_threshold: number;
  duck_ratio: number;
  fade_in_frames: number;
  fade_out_frames: number;
}

/** Padrões do áudio mestre (iguais aos do backend: F3-T19). */
export const DEFAULT_AUDIO: TimelineAudio = {
  master_asset_id: '',
  music_volume: 0.25,
  duck_threshold: 0.05,
  duck_ratio: 8,
  fade_in_frames: 0,
  fade_out_frames: 0,
};

export interface TimelineConflict {
  code: string; // ex.: scene_removed, transition_orphan, trim_clamped (F3-T20)
  op: string;
  clip?: string; // clipe do render novo, quando a edição tinha um
  edge?: string;
  delta?: string;
}

export interface TimelineDoc {
  fps: number;
  conflicts: TimelineConflict[];
  clips: TimelineClip[];
  texts: TimelineText[];
  transitions: TimelineTransition[];
  audio: TimelineAudio;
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
  const audio = isRecord(record.audio) ? record.audio : {};
  const conflicts = Array.isArray(record.conflicts)
    ? (record.conflicts as unknown[]).filter(isRecord).map((item) => ({
        code: asString(item.code),
        op: asString(item.op),
        ...(typeof item.clip === 'string' ? { clip: item.clip } : {}),
        ...(typeof item.edge === 'string' ? { edge: item.edge } : {}),
        ...(typeof item.delta === 'string' ? { delta: item.delta } : {}),
      }))
    : [];
  return {
    conflicts,
    audio: {
      master_asset_id: asString(audio.master_asset_id),
      music_volume: asNumber(audio.music_volume, DEFAULT_AUDIO.music_volume),
      duck_threshold: asNumber(audio.duck_threshold, DEFAULT_AUDIO.duck_threshold),
      duck_ratio: asNumber(audio.duck_ratio, DEFAULT_AUDIO.duck_ratio),
      fade_in_frames: asNumber(audio.fade_in_frames, DEFAULT_AUDIO.fade_in_frames),
      fade_out_frames: asNumber(audio.fade_out_frames, DEFAULT_AUDIO.fade_out_frames),
    },
    fps: asNumber(record.fps, 30),
    clips: list('clips').map((clip) => ({
      id: asString(clip.id),
      asset_id: asString(clip.asset_id),
      scene_id: asString(clip.scene_id),
      start_frame: asNumber(clip.start_frame, 0),
      frame_count: asNumber(clip.frame_count, 0),
      volume: asNumber(clip.volume, 1),
      in_frame: asNumber(clip.in_frame, 0),
      source_frames: typeof clip.source_frames === 'number' ? clip.source_frames : null,
      loop: clip.loop === true,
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
