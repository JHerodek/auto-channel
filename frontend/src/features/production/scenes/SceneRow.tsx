import { useState } from 'react';

import { t } from '@/lib/i18n';

import type { SceneRow as SceneData } from './api';
import { usePatchScene } from './api';
import { CandidatePicker } from './CandidatePicker';
import { SceneVideoControls } from './SceneVideoControls';
import { UploadClip } from './UploadClip';

interface SceneRowProps {
  projectId: string;
  productionId: string;
  scene: SceneData;
  section: string;
  narration: string;
  onEdited: (sceneId: string) => void;
}

/** Uma cena: narração (leitura), termo de busca, legenda, cadeado, clipe próprio e escolha de clipe. */
export function SceneRow({
  projectId,
  productionId,
  scene,
  section,
  narration,
  onEdited,
}: SceneRowProps) {
  const patch = usePatchScene(projectId, productionId);
  const [term, setTerm] = useState(scene.visual_query_en);
  const [caption, setCaption] = useState(scene.caption_text);
  const [picker, setPicker] = useState(false);
  const [showUpload, setShowUpload] = useState(false);
  const heading = `${t('scenes.position')} ${String(scene.position + 1)}`;

  function save(body: { visual_query_en?: string; caption_text?: string; locked?: boolean }) {
    patch.mutate(
      { sceneId: scene.id, body },
      {
        onSuccess: () => {
          onEdited(scene.id);
        },
      },
    );
  }

  return (
    <article
      aria-labelledby={`scene-${scene.id}`}
      className="flex flex-col gap-3 rounded-[var(--radius-control)] border border-border bg-surface p-4"
    >
      <header className="flex flex-wrap items-center gap-2">
        <h3 id={`scene-${scene.id}`} className="font-semibold">
          {heading}
        </h3>
        <span className="rounded-md border border-border px-2 py-0.5 text-xs text-muted">
          {t(`scenes.section.${section}`)}
        </span>
        {scene.asset_override_id ? (
          <span className="rounded-md border border-accent px-2 py-0.5 text-xs text-text">
            {t('scenes.override.badge')}
          </span>
        ) : null}
        <button
          type="button"
          aria-pressed={scene.locked}
          disabled={patch.isPending}
          title={t('scenes.lock.hint')}
          onClick={() => {
            save({ locked: !scene.locked });
          }}
          className="ml-auto rounded-md border border-border px-2 py-1 text-sm text-text"
        >
          {scene.locked ? t('scenes.lock.locked') : t('scenes.lock.free')}
        </button>
      </header>

      <SceneVideoControls projectId={projectId} productionId={productionId} scene={scene} />

      <p className="text-sm text-muted">
        <span className="font-medium text-text">{t('scenes.narration')}: </span>
        {narration}
      </p>

      <form
        className="flex flex-col gap-2 md:flex-row"
        onSubmit={(event) => {
          event.preventDefault();
          save({ visual_query_en: term.trim(), caption_text: caption });
        }}
      >
        <label className="flex flex-1 flex-col gap-1 text-sm text-muted">
          {t('scenes.term.label')}
          <input
            type="text"
            value={term}
            onChange={(event) => {
              setTerm(event.target.value);
            }}
            className="rounded-md border border-border bg-surface px-3 py-2 text-text"
          />
        </label>
        <label className="flex flex-1 flex-col gap-1 text-sm text-muted">
          {t('scenes.caption.label')}
          <input
            type="text"
            value={caption}
            onChange={(event) => {
              setCaption(event.target.value);
            }}
            className="rounded-md border border-border bg-surface px-3 py-2 text-text"
          />
        </label>
        <div className="flex items-end gap-2">
          <button type="submit" disabled={patch.isPending}>
            {t('scenes.save')}
          </button>
          <button
            type="button"
            aria-expanded={picker}
            onClick={() => {
              setPicker((open) => !open);
            }}
          >
            {t('scenes.term.searchAgain')}
          </button>
        </div>
      </form>

      {patch.isError ? (
        <p role="alert" className="text-sm text-danger-fg">
          {t('scenes.saveFailed')}
        </p>
      ) : null}

      {picker ? (
        <CandidatePicker
          projectId={projectId}
          productionId={productionId}
          sceneId={scene.id}
          initialQuery={term}
          onPicked={() => {
            onEdited(scene.id);
          }}
        />
      ) : null}

      <div>
        <button
          type="button"
          aria-expanded={showUpload}
          onClick={() => {
            setShowUpload((open) => !open);
          }}
        >
          {t('scenes.upload.toggle')}
        </button>
      </div>
      {showUpload ? (
        <UploadClip
          projectId={projectId}
          productionId={productionId}
          sceneId={scene.id}
          onUploaded={() => {
            onEdited(scene.id);
          }}
        />
      ) : null}
    </article>
  );
}
