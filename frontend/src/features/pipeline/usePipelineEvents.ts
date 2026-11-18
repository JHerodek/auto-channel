import { JOB_RULE, useEventStream } from '@/hooks/useEventStream';
import type { InvalidationRule } from '@/hooks/useEventStream';

export const PRODUCTIONS_PATH = '/api/v1/projects/{project_id}/productions';

/** Mudança de produção ou de job atualiza a esteira (SSE da F0-T16; sem polling). */
export const PIPELINE_RULES: readonly InvalidationRule[] = [
  JOB_RULE,
  { event: 'production.updated', queryKey: ['get', PRODUCTIONS_PATH] },
];

export function usePipelineEvents(): void {
  useEventStream(undefined, PIPELINE_RULES);
}
