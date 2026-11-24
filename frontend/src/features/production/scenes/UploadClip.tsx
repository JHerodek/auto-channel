import { useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import type { DragEvent } from 'react';

import { ProblemError } from '@/lib/problem';
import { t } from '@/lib/i18n';

import { scenesKey } from './api';

const ACCEPT = 'video/mp4,image/jpeg,image/png';
const MAX_BYTES = 500 * 1024 * 1024;

function parseBody(text: string): unknown {
  try {
    return JSON.parse(text) as unknown;
  } catch {
    return null;
  }
}

/** Envio com barra de progresso (fetch não informa o progresso do upload; por isso XMLHttpRequest). */
export function uploadFile(
  path: string,
  file: File,
  onProgress: (percent: number) => void,
): Promise<unknown> {
  return new Promise((resolve, reject) => {
    const form = new FormData();
    form.append('file', file);
    const xhr = new XMLHttpRequest();
    xhr.open('POST', path);
    xhr.withCredentials = true;
    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable) onProgress(Math.round((event.loaded / event.total) * 100));
    };
    xhr.onload = () => {
      const body = parseBody(xhr.responseText);
      if (xhr.status >= 200 && xhr.status < 300) resolve(body);
      else reject(new ProblemError(body ?? { title: t('problem.generic') }));
    };
    xhr.onerror = () => {
      reject(new ProblemError({ title: t('problem.generic') }));
    };
    xhr.send(form);
  });
}

interface UploadClipProps {
  projectId: string;
  productionId: string;
  sceneId: string;
  /** Chamado quando o servidor aceita o clipe. */
  onUploaded?: () => void;
}

/** Clipe próprio da cena: escolher arquivo ou arrastar e soltar; o servidor valida o arquivo. */
export function UploadClip({ projectId, productionId, sceneId, onUploaded }: UploadClipProps) {
  const queryClient = useQueryClient();
  const [percent, setPercent] = useState<number | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);

  async function send(file: File | undefined) {
    if (!file) return;
    setError(null);
    setMessage(null);
    if (file.size > MAX_BYTES) {
      setError(t('scenes.upload.tooLarge'));
      return;
    }
    setPercent(0);
    const path = `/api/v1/projects/${projectId}/productions/${productionId}/scenes/${sceneId}/actions/upload`;
    try {
      await uploadFile(path, file, setPercent);
      setMessage(t('scenes.upload.done'));
      void queryClient.invalidateQueries({ queryKey: scenesKey(projectId, productionId) });
      onUploaded?.();
    } catch (caught) {
      const title = caught instanceof ProblemError ? caught.message : t('problem.generic');
      setError(title);
    } finally {
      setPercent(null);
    }
  }

  function onDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    setDragging(false);
    void send(event.dataTransfer.files[0]);
  }

  return (
    <section aria-labelledby={`upload-${sceneId}`} className="flex flex-col gap-2">
      <h3 id={`upload-${sceneId}`} className="font-medium">
        {t('scenes.upload.title')}
      </h3>
      <div
        onDragOver={(event) => {
          event.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => {
          setDragging(false);
        }}
        onDrop={onDrop}
        className={
          dragging
            ? 'flex flex-col gap-2 rounded-md border-2 border-dashed border-accent p-4'
            : 'flex flex-col gap-2 rounded-md border-2 border-dashed border-border p-4'
        }
      >
        <p className="text-sm text-muted">{t('scenes.upload.help')}</p>
        <label className="w-fit cursor-pointer rounded-md border border-border px-3 py-1.5 text-sm text-text hover:bg-surface-2">
          {t('scenes.upload.choose')}
          <input
            type="file"
            accept={ACCEPT}
            className="sr-only"
            onChange={(event) => {
              void send(event.target.files?.[0]);
              event.target.value = '';
            }}
          />
        </label>
      </div>
      {percent !== null ? (
        <div className="flex flex-col gap-1">
          <progress
            max={100}
            value={percent}
            aria-label={t('scenes.upload.progressLabel')}
            className="w-full"
          />
          <p role="status" className="text-sm text-muted">
            {t('scenes.upload.progress').replace('{percent}', String(percent))}
          </p>
        </div>
      ) : null}
      {message ? <p role="status">{message}</p> : null}
      {error ? (
        <p role="alert" className="text-sm text-danger-fg">
          {error}
        </p>
      ) : null}
    </section>
  );
}
