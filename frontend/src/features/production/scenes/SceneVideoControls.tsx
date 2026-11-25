// Origem do visual da cena e "Gerar com IA" (F3-T25): escolha da origem, prompt, custo estimado,
// confirmação e marcação de conteúdo sintético. O custo vem do servidor (`estimate-video`) e a
// geração só é enfileirada com a confirmação desse valor (`confirmed_cost_usd`).
import { useState } from 'react';

import { ConfirmDialog } from '@/components/ConfirmDialog';
import { t } from '@/lib/i18n';

import type { SceneRow, VideoEstimate } from './api';
import { useEstimateSceneVideo, useGenerateSceneVideo, usePatchScene } from './api';

const ORIGINS = ['stock', 'ai_image', 'ai_video'] as const;
type Origin = (typeof ORIGINS)[number];

interface Props {
  projectId: string;
  productionId: string;
  scene: SceneRow;
}

export function SceneVideoControls({ projectId, productionId, scene }: Props) {
  const patch = usePatchScene(projectId, productionId);
  const generate = useGenerateSceneVideo(projectId, productionId);
  const [prompt, setPrompt] = useState(scene.video_prompt);
  const estimate = useEstimateSceneVideo(projectId, productionId);
  const [confirming, setConfirming] = useState(false);
  const synthetic = scene.visual_source === 'ai_video' || scene.visual_source === 'ai_image';
  const isVideo = scene.visual_source === 'ai_video';

  return (
    <section aria-label={t('scenes.video.section')} className="flex flex-col gap-2 text-sm">
      <div className="flex flex-wrap items-end gap-2">
        <label className="flex flex-col gap-1 text-muted">
          {t('scenes.origin.label')}
          <select
            value={scene.visual_source}
            disabled={patch.isPending}
            onChange={(event) => {
              patch.mutate({
                sceneId: scene.id,
                body: { visual_source: event.target.value as Origin },
              });
            }}
            className="rounded-md border border-border bg-bg px-2 py-1 text-text"
          >
            {ORIGINS.map((origin) => (
              <option key={origin} value={origin}>
                {t(`scenes.origin.${origin}`)}
              </option>
            ))}
          </select>
        </label>
        {synthetic ? (
          <span className="rounded-md border border-accent px-2 py-0.5 text-xs text-text">
            {t('scenes.synthetic.badge')}
          </span>
        ) : null}
      </div>

      {isVideo ? (
        <div className="flex flex-col gap-2">
          <label className="flex flex-col gap-1 text-muted">
            {t('scenes.video.prompt')}
            <textarea
              value={prompt}
              maxLength={1000}
              rows={2}
              onChange={(event) => {
                setPrompt(event.target.value);
              }}
              onBlur={() => {
                if (prompt !== scene.video_prompt) {
                  patch.mutate({ sceneId: scene.id, body: { video_prompt: prompt } });
                }
              }}
              className="rounded-md border border-border bg-bg px-2 py-1 text-text"
            />
          </label>
          <div>
            <button
              type="button"
              disabled={generate.isPending || estimate.isPending || prompt.trim() === ''}
              className="rounded-[var(--radius-control)] border border-border px-3 py-1.5 text-sm text-text disabled:opacity-50"
              onClick={() => {
                estimate.mutate(scene.id, {
                  onSuccess: () => {
                    setConfirming(true);
                  },
                });
              }}
            >
              {t('scenes.video.generate')}
            </button>
          </div>
          {generate.isSuccess ? (
            <p role="status" className="text-xs text-muted">
              {t('scenes.video.queued')}
            </p>
          ) : null}
          {estimate.isError ? (
            <p role="alert" className="text-xs text-danger-fg">
              {t('scenes.video.estimateFailed')}
            </p>
          ) : null}
          {generate.isError ? (
            <p role="alert" className="text-xs text-danger-fg">
              {t('scenes.video.failed')}
            </p>
          ) : null}
        </div>
      ) : null}

      <ConfirmDialog
        open={confirming && estimate.data !== undefined}
        title={t('scenes.video.confirmTitle')}
        description={estimate.data ? <EstimateSummary estimate={estimate.data} /> : ''}
        confirmLabel={t('scenes.video.confirmAction')}
        onConfirm={() => {
          setConfirming(false);
          if (estimate.data)
            generate.mutate({ sceneId: scene.id, costUsd: estimate.data.cost_usd });
        }}
        onCancel={() => {
          setConfirming(false);
        }}
      />
    </section>
  );
}

function usd(value: number): string {
  return `US$ ${value.toFixed(2).replace('.', ',')}`;
}

/** Custo, provedor e gasto do mês, exatamente como o servidor calculou. */
function EstimateSummary({ estimate }: { estimate: VideoEstimate }) {
  return (
    <div className="flex flex-col gap-1">
      <p>
        {t('scenes.video.confirmCost')}: {usd(estimate.cost_usd)}
        {estimate.provider ? ` (${estimate.provider})` : ''}
      </p>
      {estimate.month_cap_usd !== null ? (
        <p>
          {t('scenes.video.monthSpent')
            .replace('{spent}', usd(estimate.month_spent_usd))
            .replace('{cap}', usd(estimate.month_cap_usd))}
        </p>
      ) : null}
      {estimate.would_exceed ? (
        <p role="alert" className="text-danger-fg">
          {t('scenes.video.wouldExceed')}
        </p>
      ) : null}
    </div>
  );
}
