// Construtores puros das operações da timeline (F3-T16a/T16b). O servidor valida tudo; aqui só
// montamos o corpo certo e recusamos o que já é inválido, para o usuário ver o motivo antes.
import { t } from '@/lib/i18n';

import { secondsLabel } from './timelineMath';
import type { TextPreset, TimelineClip, TimelineDoc, TimelineText } from './types';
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
export const TEXT_MAX_LENGTH = 80;
/** Duração padrão de uma transição, em segundos (15 quadros a 30 fps). */
export const TRANSITION_DEFAULT_SECONDS = 0.5;

/** Dividir só é possível dentro de um clipe, a pelo menos 1 quadro de cada borda. */
export function splitReason(doc: TimelineDoc, frame: number): string | null {
  const clip = clipAtFrame(doc, frame);
  if (clip === undefined) return t('editor.reason.splitOutside');
  if (frame - clip.start_frame < 1 || clipEnd(clip) - frame < 1) {
    return t('editor.reason.splitEdge');
  }
  return null;
}

export function splitOp(doc: TimelineDoc, frame: number): TimelineOp | null {
  const clip = clipAtFrame(doc, frame);
  if (clip === undefined || splitReason(doc, frame) !== null) return null;
  return { op: 'split', clip: clip.id, at_frame: frame };
}

/**
 * Por que aparar essa borda em `delta` quadros não é possível (ou `null` se é). Espelha o
 * servidor: o clipe fica com pelo menos 1 quadro e não passa dos limites da fonte.
 */
export function clipTrimReason(
  clip: TimelineClip,
  edge: 'start' | 'end',
  delta: number,
): string | null {
  if (edge === 'start') {
    if (clip.frame_count - delta < 1) return t('editor.reason.trimTooFar');
    if (clip.in_frame + delta < 0) return t('editor.reason.trimBeforeSource');
    return null;
  }
  if (clip.frame_count + delta < 1) return t('editor.reason.trimTooFar');
  if (
    !clip.loop &&
    clip.source_frames !== null &&
    clip.in_frame + clip.frame_count + delta > clip.source_frames
  ) {
    return t('editor.reason.trimPastSource');
  }
  return null;
}

/** O mesmo para um texto: posição livre, mínimo de 1 quadro e nunca antes do quadro 0. */
export function textTrimReason(
  text: TimelineText,
  edge: 'start' | 'end',
  delta: number,
): string | null {
  const count = edge === 'start' ? text.frame_count - delta : text.frame_count + delta;
  if (count < 1) return t('editor.reason.trimTooFar');
  if (edge === 'start' && text.start_frame + delta < 0) return t('editor.reason.textBeforeZero');
  return null;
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

/** Mover um texto para um quadro (posição livre; nunca antes de 0). */
export function moveTextOp(textId: string, toFrame: number): TimelineOp | null {
  if (!Number.isInteger(toFrame) || toFrame < 0) return null;
  return { op: 'move', clip: textId, to_frame: toFrame };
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

/** Textos e transições ligados ao clipe: excluí-lo os leva junto (pede confirmação). */
export function clipAttachments(
  doc: TimelineDoc,
  clip: TimelineClip,
): { texts: number; transitions: number } {
  const texts = doc.texts.filter(
    (text) =>
      text.start_frame < clipEnd(clip) && text.start_frame + text.frame_count > clip.start_frame,
  ).length;
  const transitions = doc.transitions.filter(
    (item) => item.from_clip === clip.id || item.to_clip === clip.id,
  ).length;
  return { texts, transitions };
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
    text: trimmed.slice(0, TEXT_MAX_LENGTH),
    preset,
  };
}

/**
 * Editar um texto existente. O servidor ainda não tem uma operação de edição de texto
 * (TODO(F3-T17): `edit_text`), então o cliente troca o item: exclui o antigo e cria o novo
 * na mesma posição e duração, como duas operações seguidas (desfazer vale por operação).
 */
export function editTextOps(
  item: TimelineText,
  changes: { text: string; preset: TextPreset },
): TimelineOp[] | null {
  const trimmed = changes.text.trim();
  if (trimmed === '') return null;
  return [
    { op: 'delete', clip: item.id, ripple: true },
    {
      op: 'add_text',
      start_frame: item.start_frame,
      frame_count: item.frame_count,
      text: trimmed.slice(0, TEXT_MAX_LENGTH),
      preset: changes.preset,
    },
  ];
}

/** Máximo de quadros de uma transição entre dois clipes: metade do menor (regra do compilador). */
export function maxTransitionFrames(from: TimelineClip, to: TimelineClip): number {
  return Math.floor(Math.min(from.frame_count, to.frame_count) / 2);
}

/** Por que essa duração de transição é inválida (ou `null`), com a mesma mensagem do servidor. */
export function transitionReason(
  from: TimelineClip,
  to: TimelineClip,
  frames: number,
  fps: number,
): string | null {
  if (!Number.isInteger(frames) || frames < 1) return t('editor.reason.transitionMin');
  const max = maxTransitionFrames(from, to);
  if (frames > max) {
    return t('editor.reason.transitionMax')
      .replace('{max}', String(max))
      .replace('{seconds}', secondsLabel(max, fps));
  }
  return null;
}
