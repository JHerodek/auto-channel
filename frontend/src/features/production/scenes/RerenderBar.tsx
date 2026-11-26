import { useState } from 'react';

import { Button } from '@/components/Button';
import { t } from '@/lib/i18n';

import { useRenderPlan, useRerender } from './api';
import { JobProgress } from '../../queue/JobProgress';
import { isTerminal, useJob } from '../storyboard/job';

interface RerenderBarProps {
  projectId: string;
  productionId: string;
  changedCount: number;
  /** Qualquer cena do roteiro atual: a rota do contrato exige uma, o servidor refaz tudo. */
  anchorSceneId: string;
}

/** Barra fixa: quantas cenas mudaram, quantos segmentos serão renderizados e o botão de re-render. */
export function RerenderBar({
  projectId,
  productionId,
  changedCount,
  anchorSceneId,
}: RerenderBarProps) {
  const plan = useRenderPlan(projectId, productionId);
  const rerender = useRerender(projectId, productionId);
  const [jobId, setJobId] = useState<string | null>(null);
  const job = useJob(jobId);
  const running = jobId !== null && !isTerminal(job.data?.status);
  const toRender = plan.data?.to_render ?? 0;
  const total = plan.data?.total ?? 0;
  const summary = t('scenes.rerender.summary')
    .replace('{changed}', String(changedCount))
    .replace('{toRender}', String(toRender))
    .replace('{total}', String(total));

  return (
    <div className="sticky bottom-0 flex flex-col gap-2 border-t border-border bg-surface p-3">
      <p className="text-sm text-text">{summary}</p>
      {rerender.isError ? (
        <p role="alert" className="text-sm text-danger-fg">
          {t('scenes.rerender.failed')}
        </p>
      ) : null}
      {running ? (
        <JobProgress
          value={job.data?.progress ?? null}
          message={job.data?.progress_message ?? null}
        />
      ) : null}
      <div>
        <Button
          variant="primary"
          disabled={running || rerender.isPending || toRender === 0}
          onClick={() => {
            rerender.mutate(anchorSceneId, {
              onSuccess: (accepted) => {
                setJobId(accepted.job_id);
              },
            });
          }}
        >
          {toRender === 0 ? t('scenes.rerender.none') : t('scenes.rerender.button')}
        </Button>
      </div>
    </div>
  );
}
