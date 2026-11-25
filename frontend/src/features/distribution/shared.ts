// Constantes e formatação da tela Publicações (F5-T11), compartilhadas entre as peças da feature.
import type { InvalidationRule } from '@/hooks/useEventStream';
import { t } from '@/lib/i18n';

export const PUBLICATIONS_PATH = '/api/v1/projects/{project_id}/publications';
export const PLATFORMS_PATH = '/api/v1/projects/{project_id}/platforms';
export const CANCEL_PATH =
  '/api/v1/projects/{project_id}/publications/{publication_id}/actions/cancel';
export const RETRY_PATH =
  '/api/v1/projects/{project_id}/publications/{publication_id}/actions/retry';

/** Chave (prefixo) das publicações de um projeto: casa com toda página e filtro desse projeto. */
export function publicationsKey(projectId: string) {
  return ['get', PUBLICATIONS_PATH, { params: { path: { project_id: projectId } } }] as const;
}

/** Chave das contas e cotas de um projeto. */
export function platformsKey(projectId: string) {
  return ['get', PLATFORMS_PATH, { params: { path: { project_id: projectId } } }] as const;
}

/** Sem polling: o envio muda o job (`job.updated`) e a publicação (`publication.updated`). */
export function publicationRules(projectId: string): readonly InvalidationRule[] {
  return [
    { event: 'job.updated', queryKey: publicationsKey(projectId) },
    { event: 'publication.updated', queryKey: publicationsKey(projectId) },
    { event: 'job.updated', queryKey: platformsKey(projectId) },
    { event: 'publication.updated', queryKey: platformsKey(projectId) },
  ];
}

/** Foco visível por token (cor e distância), igual em todos os controles da tela. */
export const FOCUS_RING =
  'focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent';

/**
 * O schema gerado tipa `platform` e `status` como `string` (sem enum), então a lista vem daqui:
 * um único lugar para o filtro, os rótulos e as siglas.
 */
export const PLATFORM_OPTIONS = ['youtube', 'tiktok', 'instagram', 'facebook', 'x'] as const;
export const STATUS_OPTIONS = [
  'queued',
  'uploading',
  'scheduled_remote',
  'private_unaudited',
  'uploaded',
  'failed',
] as const;

/** Redes sem agendamento nativo: o app precisa estar aberto na hora (ARQUITETURA §5.5). */
export const NO_NATIVE_SCHEDULE: ReadonlySet<string> = new Set(['tiktok', 'instagram']);

const PLATFORM_BADGE: Record<string, string> = {
  youtube: 'YT',
  tiktok: 'TT',
  instagram: 'IG',
  facebook: 'FB',
  x: 'X',
};

export function platformName(platform: string): string {
  const key = `distribution.platform.${platform}`;
  const text = t(key);
  return text === key ? platform : text;
}

/** Sigla decorativa ao lado do nome (o nome é sempre exibido: nunca só ícone). */
export function platformBadge(platform: string): string {
  return PLATFORM_BADGE[platform] ?? platform.slice(0, 2).toUpperCase();
}

/** Data e hora no fuso do projeto (não no do navegador). */
export function formatDateTime(value: string, timeZone: string): string {
  return new Intl.DateTimeFormat('pt-BR', {
    timeZone,
    dateStyle: 'short',
    timeStyle: 'short',
  }).format(new Date(value));
}

/** Só a hora, no fuso do projeto (quando a cota reinicia). */
export function formatTime(value: string, timeZone: string): string {
  return new Intl.DateTimeFormat('pt-BR', { timeZone, timeStyle: 'short' }).format(new Date(value));
}
