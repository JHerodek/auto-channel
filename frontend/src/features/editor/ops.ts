// Construtores puros das operações da timeline (F3-T16a/T16b). O servidor valida tudo; aqui só
// montamos o corpo certo e recusamos o que já é inválido, para o usuário ver o motivo antes.
import type { TextPreset, TimelineDoc } from './types';
import { clipAtFrame, clipEnd } from './types';

export type TimelineOp =
  | { op: 'trim'; clip: string; edge: 'start' | 'end'; delta: number }
  | { op: 'split'; clip: string; at_frame: number }
  | { op: 'move'; clip: string; to_index: number }
  | { op: 'move'; clip: string; to_frame: number }
  | { op: 'delete'; clip: string; ripple: true }
  | { op: 'set_volume'; clip: string; volume: number }
  | { op: 'add_text'; start_frame: number; frame_count: number; text: string; preset: TextPreset }
  | { op: 'set_transition'; from_clip: string; to_clip: string; kind: string; frame_count: number }
  | {
      op: 'set_audio';
      music_volume?: number;
      duck_threshold?: number;
      duck_ratio?: number;
      fade_in_frames?: number;
      fade_out_frames?: number;
    };

export const TEXT_DEFAULT_SECONDS = 2;

/** Dividir só é possível dentro de um clipe, a pelo menos 1 quadro de cada borda. */
export function splitReason(doc: TimelineDoc, frame: number): string | null {
  const clip = clipAtFrame(doc, frame);
  if (clip === undefined) return 'O cursor não está sobre um clipe.';
  if (frame - clip.start_frame < 1 || clipEnd(clip) - frame < 1) {
    return 'Mova o cursor para dentro do clipe: a divisão precisa de pelo menos 1 quadro em cada lado.';
  }
  return null;
}

export function splitOp(doc: TimelineDoc, frame: number): TimelineOp | null {
  const clip = clipAtFrame(doc, frame);
  if (clip === undefined || splitReason(doc, frame) !== null) return null;
  return { op: 'split', clip: clip.id, at_frame: frame };
}

/** Aparar uma borda em `delta` quadros (positivo = para dentro do clipe no início, ou para fora no fim). */
export function trimOp(
  clip: { id: string },
  edge: 'start' | 'end',
  delta: number,
): TimelineOp | null {
  if (!Number.isInteger(delta) || delta === 0) return null;
  return { op: 'trim', clip: clip.id, edge, delta };
}

/** Mover: `to_index` é a posição final na lista de clipes. */
export function moveOp(clipId: string, toIndex: number): TimelineOp {
  return { op: 'move', clip: clipId, to_index: toIndex };
}

/** Índice de destino pelo ponto médio: o clipe é solto antes de quem tem o meio à direita do ponto. */
export function dropIndex(doc: TimelineDoc, draggedId: string, pointerFrame: number): number {
  const others = doc.clips.filter((clip) => clip.id !== draggedId);
  let index = 0;
  for (const clip of others) {
    const middle = clip.start_frame + clip.frame_count / 2;
    if (pointerFrame > middle) index += 1;
  }
  return index;
}

/** Excluir sempre com ripple: o modelo é magnético, não existe buraco na timeline. */
export function deleteOp(clipId: string): TimelineOp {
  return { op: 'delete', clip: clipId, ripple: true };
}

export function volumeOp(clipId: string, volume: number): TimelineOp | null {
  if (!Number.isFinite(volume) || volume < 0 || volume > 2) return null;
  return { op: 'set_volume', clip: clipId, volume };
}

export function addTextOp(
  frame: number,
  fps: number,
  text: string,
  preset: TextPreset,
): TimelineOp | null {
  const trimmed = text.trim();
  if (trimmed === '') return null;
  return {
    op: 'add_text',
    start_frame: frame,
    frame_count: TEXT_DEFAULT_SECONDS * fps,
    text: trimmed.slice(0, 80),
    preset,
  };
}
