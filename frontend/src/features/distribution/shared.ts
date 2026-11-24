// Constantes e formatação da tela Publicações (F5-T11), compartilhadas entre as peças da feature.
import type { InvalidationRule } from '@/hooks/useEventStream';
import { t } from '@/lib/i18n';

export const PUBLICATIONS_PATH = '/api/v1/projects/{project_id}/publications';
export const PLATFORMS_PATH = '/api/v1/projects/{project_id}/platforms';
export const CANCEL_PATH =
  '/api/v1/projects/{project_id}/publications/{publication_id}/actions/cancel';
export const RETRY_PATH =
  '/api/v1/projects/{project_id}/publications/{publication_id}/actions/retry';

/** Sem polling: o envio muda o job (`job.updated`) e a publicação (`publication.updated`). */
export const PUBLICATION_RULES: readonly InvalidationRule[] = [
  { event: 'job.updated', queryKey: ['get', PUBLICATIONS_PATH] },
  { event: 'publication.updated', queryKey: ['get', PUBLICATIONS_PATH] },
  { event: 'job.updated', queryKey: ['get', PLATFORMS_PATH] },
  { event: 'publication.updated', queryKey: ['get', PLATFORMS_PATH] },
];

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
