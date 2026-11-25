import { useState } from 'react';

import { Button } from '@/components/Button';
import { Skeleton } from '@/components/Skeleton';
import { useToast } from '@/components/Toaster';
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
  /** O roteiro ainda está carregando: mostra um esqueleto no lugar da narração. */
  narrationLoading?: boolean;
  onEdited: (sceneId: string) => void;
}

/** Uma cena: narração (leitura), termo de busca, legenda, cadeado, clipe próprio e escolha de clipe. */
export function SceneRow({
  projectId,
  productionId,
  scene,
  section,
  narration,
  narrationLoading = false,
  onEdited,
}: SceneRowProps) {
  const patch = usePatchScene(projectId, productionId);
  const toast = useToast();
  const [picker, setPicker] = useState(false);
  const [showUpload, setShowUpload] = useState(false);
  const heading = `${t('scenes.position')} ${String(scene.position + 1)}`;

  function save(
    body: { visual_query_en?: string; caption_text?: string; locked?: boolean },
    countsAsEdit: boolean,
  ) {
    patch.mutate(
      { sceneId: scene.id, body },
      {
        onSuccess: () => {
          toast.show(t('scenes.saved'), 'success');
          // Só mudanças que alteram o vídeo entram na conta do re-render (o cadeado não).
          if (countsAsEdit) onEdited(scene.id);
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
        <Button
          aria-pressed={scene.locked}
          disabled={patch.isPending}
          title={t('scenes.lock.hint')}
          onClick={() => {
            save({ locked: !scene.locked }, false);
          }}
          className="ml-auto"
        >
          {scene.locked ? t('scenes.lock.locked') : t('scenes.lock.free')}
        </Button>
      </header>

      <SceneVideoControls projectId={projectId} productionId={productionId} scene={scene} />

      {narrationLoading ? (
        <Skeleton rows={1} label={t('scenes.narration.loading')} />
      ) : (
        <p className="text-sm text-muted">
          <span className="font-medium text-text">{t('scenes.narration')}: </span>
          {narration}
        </p>
      )}

      <SceneEditForm
        // O rascunho recomeça do servidor quando o termo ou a legenda mudam lá (trocar o clipe).
        key={`${scene.id}:${scene.visual_query_en}:${scene.caption_text}`}
        scene={scene}
        pending={patch.isPending}
        pickerOpen={picker}
        onSave={(term, caption) => {
          const changed = term !== scene.visual_query_en || caption !== scene.caption_text;
          save({ visual_query_en: term, caption_text: caption }, changed);
        }}
        onTogglePicker={() => {
          setPicker((open) => !open);
        }}
      />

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
          initialQuery={scene.visual_query_en}
          onPicked={() => {
            onEdited(scene.id);
          }}
        />
      ) : null}

      <div>
        <Button
          aria-expanded={showUpload}
          onClick={() => {
            setShowUpload((open) => !open);
          }}
        >
          {t('scenes.upload.toggle')}
        </Button>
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

interface SceneEditFormProps {
  scene: SceneData;
  pending: boolean;
  pickerOpen: boolean;
  onSave: (term: string, caption: string) => void;
  onTogglePicker: () => void;
}

/** Termo de busca e legenda: rascunho local, recriado (via `key` no pai) quando o servidor muda. */
function SceneEditForm({ scene, pending, pickerOpen, onSave, onTogglePicker }: SceneEditFormProps) {
  const [term, setTerm] = useState(scene.visual_query_en);
  const [caption, setCaption] = useState(scene.caption_text);
  return (
    <form
      className="flex flex-col gap-2 md:flex-row"
      onSubmit={(event) => {
        event.preventDefault();
        onSave(term.trim(), caption);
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
        <Button type="submit" variant="primary" disabled={pending}>
          {t('scenes.save')}
        </Button>
        <Button aria-expanded={pickerOpen} onClick={onTogglePicker}>
          {t('scenes.term.searchAgain')}
        </Button>
      </div>
    </form>
  );
}
