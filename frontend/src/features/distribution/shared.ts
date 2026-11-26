// Constantes e formatação da tela Publicações (F5-T11), compartilhadas entre as peças da feature.
import type { components } from '@/api/schema';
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

type PublicationRow = components['schemas']['PublicationRowOut'];

/** Rede e status vêm do schema gerado: um valor novo do backend quebra o typecheck abaixo. */
export type Platform = PublicationRow['platform'];
export type PublicationStatus = PublicationRow['status'];

/** Chave do rótulo (em `locales/pt-BR.json`) de cada rede; `satisfies` exige uma por valor do schema. */
const PLATFORM_LABEL_KEY = {
  youtube: 'distribution.platform.youtube',
  tiktok: 'distribution.platform.tiktok',
  instagram: 'distribution.platform.instagram',
  facebook: 'distribution.platform.facebook',
  x: 'distribution.platform.x',
} as const satisfies Record<Platform, string>;

/** Chave do rótulo de cada status de publicação. */
const STATUS_LABEL_KEY = {
  queued: 'distribution.pubStatus.queued',
  uploading: 'distribution.pubStatus.uploading',
  scheduled_remote: 'distribution.pubStatus.scheduled_remote',
  private_unaudited: 'distribution.pubStatus.private_unaudited',
  uploaded: 'distribution.pubStatus.uploaded',
  failed: 'distribution.pubStatus.failed',
} as const satisfies Record<PublicationStatus, string>;

export interface FilterOption<T extends string> {
  value: T;
  label: string;
}

/** Opções do filtro de rede, na ordem do schema, com o rótulo em português. */
export const PLATFORM_OPTIONS: readonly FilterOption<Platform>[] = (
  Object.keys(PLATFORM_LABEL_KEY) as Platform[]
).map((value) => ({ value, label: t(PLATFORM_LABEL_KEY[value]) }));

/** Opções do filtro de status de publicação. */
export const STATUS_OPTIONS: readonly FilterOption<PublicationStatus>[] = (
  Object.keys(STATUS_LABEL_KEY) as PublicationStatus[]
).map((value) => ({ value, label: t(STATUS_LABEL_KEY[value]) }));

/** Valor vindo da URL só vira filtro se for um valor do schema; o resto é ignorado. */
export function parsePlatform(value: string | null): Platform | '' {
  return PLATFORM_OPTIONS.find((option) => option.value === value)?.value ?? '';
}

export function parseStatus(value: string | null): PublicationStatus | '' {
  return STATUS_OPTIONS.find((option) => option.value === value)?.value ?? '';
}

/** Redes sem agendamento nativo: o app precisa estar aberto na hora (ARQUITETURA §5.5). */
export const NO_NATIVE_SCHEDULE: ReadonlySet<string> = new Set(['tiktok', 'instagram']);

const PLATFORM_BADGE = {
  youtube: 'YT',
  tiktok: 'TT',
  instagram: 'IG',
  facebook: 'FB',
  x: 'X',
} as const satisfies Record<Platform, string>;

export function platformName(platform: Platform): string {
  return t(PLATFORM_LABEL_KEY[platform]);
}

/** Sigla decorativa ao lado do nome (o nome é sempre exibido: nunca só ícone). */
export function platformBadge(platform: Platform): string {
  return PLATFORM_BADGE[platform];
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
