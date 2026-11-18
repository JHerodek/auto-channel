// Pendência de geração (SEO/thumbnails) em REVIEW: derivada do último job do tipo, sem estado novo.
import { api } from '@/api/client';
import { useEventStream } from '@/hooks/useEventStream';

const JOBS_PATH = '/api/v1/jobs';
const FAILED_STATUSES = new Set(['failed', 'dead']);
const ACTIVE_STATUSES = new Set(['queued', 'leased']);

export type GenerationJobType = 'seo.generate' | 'thumbnail.generate';

interface GenerationFailure {
  /** O job mais recente deste tipo para a produção terminou em `failed`/`dead`. */
  failed: boolean;
  /** Quando o job que falhou foi criado (para comparar com versões geradas depois). */
  failedAt: string | null;
  /** O job mais recente deste tipo para a produção está na fila ou em execução. */
  active: boolean;
}

/**
 * A API de produção não guarda "geração falhou" porque REVIEW não aceita `fail`. A pendência sai do
 * job mais recente do tipo para a produção (`GET /api/v1/jobs?production_id=…&limit=1`; o servidor
 * filtra por projeto e produção e ordena do mais novo, então o volume de outros jobs não importa):
 * uma nova geração enfileirada ou concluída vira o último job e o aviso some sozinho.
 */
export function useGenerationFailure(
  projectId: string,
  productionId: string,
  jobType: GenerationJobType,
): GenerationFailure {
  useEventStream();
  const jobs = api.useQuery(
    'get',
    JOBS_PATH,
    {
      params: {
        query: { type: jobType, project_id: projectId, production_id: productionId, limit: 1 },
      },
    },
    { enabled: projectId !== '' && productionId !== '', retry: false },
  );
  const latest = jobs.data?.items[0];
  if (latest && FAILED_STATUSES.has(latest.status)) {
    return { failed: true, failedAt: latest.created_at, active: false };
  }
  return { failed: false, failedAt: null, active: !!latest && ACTIVE_STATUSES.has(latest.status) };
}
