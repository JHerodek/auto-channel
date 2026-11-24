// Origem do visual da cena e "Gerar com IA" (F3-T25): escolha da origem, prompt, custo estimado,
// confirmação e marcação de conteúdo sintético. A geração só é enfileirada com a confirmação.
import { useState } from 'react';

import { api } from '@/api/client';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { t } from '@/lib/i18n';

import type { SceneRow } from './api';
import { useGenerateSceneVideo, usePatchScene } from './api';

const ORIGINS = ['stock', 'ai_image', 'ai_video'] as const;
type Origin = (typeof ORIGINS)[number];

interface Props {
  projectId: string;
  productionId: string;
  scene: SceneRow;
}

/** Custo estimado do clipe: só o Veo cobra por segundo; o ComfyUI roda na máquina do usuário. */
export function estimateVideoCost(
  values: Record<string, unknown> | undefined,
  provider: string | null | undefined,
  durationS: number,
): number | null {
  if (values === undefined) return null;
  if (provider !== 'veo') return provider === 'comfyui' ? 0 : null;
  const veo = values.veo;
  const price =
    typeof values.price_per_second_usd === 'number' ? values.price_per_second_usd : null;
  const clip = typeof values.clip_seconds === 'number' ? values.clip_seconds : null;
  const veoClip =
    typeof veo === 'object' &&
    veo !== null &&
    typeof (veo as { clip_seconds?: unknown }).clip_seconds === 'number'
      ? (veo as { clip_seconds: number }).clip_seconds
      : clip;
  if (price === null || veoClip === null) return null;
  return Math.round(Math.min(durationS, veoClip) * price * 100) / 100;
}

export function SceneVideoControls({ projectId, productionId, scene }: Props) {
  const patch = usePatchScene(projectId, productionId);
  const generate = useGenerateSceneVideo(projectId, productionId);
  const [prompt, setPrompt] = useState(scene.video_prompt);
  const [confirming, setConfirming] = useState(false);
  const settings = api.useQuery(
    'get',
    '/api/v1/projects/{project_id}/settings/{namespace}',
    { params: { path: { project_id: projectId, namespace: 'video_gen' } } },
    { enabled: projectId !== '' },
  );
  const resolved = settings.data;
  const values = resolved && 'values' in resolved ? resolved.values : undefined;
  const cost = estimateVideoCost(
    values,
    scene.video_gen_provider ?? 'comfyui',
    scene.target_duration_s,
  );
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
              disabled={generate.isPending || prompt.trim() === ''}
              className="rounded-[var(--radius-control)] border border-border px-3 py-1.5 text-sm text-text disabled:opacity-50"
              onClick={() => {
                setConfirming(true);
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
          {generate.isError ? (
            <p role="alert" className="text-xs text-danger-fg">
              {t('scenes.video.failed')}
            </p>
          ) : null}
        </div>
      ) : null}

      <ConfirmDialog
        open={confirming}
        title={t('scenes.video.confirmTitle')}
        description={
          cost === null
            ? t('scenes.video.confirmUnknownCost')
            : `${t('scenes.video.confirmCost')}: US$ ${cost.toFixed(2).replace('.', ',')}`
        }
        confirmLabel={t('scenes.video.confirmAction')}
        onConfirm={() => {
          setConfirming(false);
          generate.mutate(scene.id);
        }}
        onCancel={() => {
          setConfirming(false);
        }}
      />
    </section>
  );
}
