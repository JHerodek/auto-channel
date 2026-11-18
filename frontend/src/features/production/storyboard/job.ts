import { api } from '@/api/client';

const JOB_PATH = '/api/v1/jobs/{job_id}';
const TERMINAL: readonly string[] = ['succeeded', 'failed', 'dead', 'cancelled'];

/** Um clipe candidato da busca de stock (vem no `result` do job `assets.search`). */
export interface ClipCandidate {
  external_id: string;
  preview_url: string;
  author: string;
  page_url: string;
  duration_s: number;
  license: string;
}

/** Lê os candidatos do `result` do job sem confiar no formato: entrada desconhecida vira lista vazia. */
export function readCandidates(result: unknown): ClipCandidate[] {
  if (typeof result !== 'object' || result === null || !('candidates' in result)) return [];
  const raw = result.candidates;
  if (!Array.isArray(raw)) return [];
  return raw.flatMap((item): ClipCandidate[] => {
    if (typeof item !== 'object' || item === null) return [];
    const c = item as Record<string, unknown>;
    if (typeof c.external_id !== 'string' || typeof c.preview_url !== 'string') return [];
    return [
      {
        external_id: c.external_id,
        preview_url: c.preview_url,
        author: typeof c.author === 'string' ? c.author : '',
        page_url: typeof c.page_url === 'string' ? c.page_url : '',
        duration_s: typeof c.duration_s === 'number' ? c.duration_s : 0,
        license: typeof c.license === 'string' ? c.license : '',
      },
    ];
  });
}

/** Acompanha um job até um estado final; enquanto está em andamento, consulta a cada 1 s. */
export function useJob(jobId: string | null) {
  return api.useQuery(
    'get',
    JOB_PATH,
    { params: { path: { job_id: jobId ?? '' } } },
    {
      enabled: jobId !== null,
      refetchInterval: (query) => {
        const status = query.state.data?.status;
        return status && TERMINAL.includes(status) ? false : 1000;
      },
    },
  );
}

export function isTerminal(status: string | undefined): boolean {
  return status !== undefined && TERMINAL.includes(status);
}
