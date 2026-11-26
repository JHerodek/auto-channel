// Tipos de transição oferecidos no editor (F3-T18, passo 2).
// A lista vem de `GET /api/v1/render/transitions` (o `xfade` do FFmpeg fixado em `ffmpeg.lock`).
// Esta lista fixa é a reserva enquanto a resposta não chega ou se ela falhar.
import { api } from '@/api/client';
import { t } from '@/lib/i18n';

export const FALLBACK_TRANSITION_KINDS = [
  'none',
  'fade',
  'fadeblack',
  'dissolve',
  'wipeleft',
  'slideleft',
] as const;

/** Tipo de transição: o nome do `xfade` (ou `none`, que remove a transição). */
export type TransitionKind = string;

/** Tipos oferecidos no seletor: os do servidor, com "Sem transição" sempre primeiro. */
export function mergeTransitionKinds(fromServer: readonly string[] | undefined): string[] {
  const kinds = (fromServer ?? []).filter((kind) => kind !== '' && kind !== 'none');
  return ['none', ...(kinds.length > 0 ? kinds : FALLBACK_TRANSITION_KINDS.slice(1))];
}

/** Rótulo pt-BR do tipo; sem tradução, mostra o nome do `xfade` como o servidor o devolveu. */
export function transitionKindLabel(kind: string): string {
  const key = `editor.transition.${kind}`;
  const text = t(key);
  return text === key ? kind : text;
}

export function useTransitionKinds(): string[] {
  const query = api.useQuery(
    'get',
    '/api/v1/render/transitions',
    {},
    { staleTime: Infinity, retry: false },
  );
  return mergeTransitionKinds(query.data?.kinds);
}

/** Duração padrão: meio segundo, em quadros inteiros. */
export function defaultTransitionFrames(fps: number): number {
  return Math.round(fps / 2);
}

/**
 * Quadros que a transição "consome" de cada clipe vizinho: o compilador arredonda a duração para
 * par e tira metade de cada lado (F3-T13).
 */
export function consumedPerSide(frames: number): number {
  return Math.ceil(frames / 2);
}
