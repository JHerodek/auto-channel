// Importação do CSV do YouTube Studio (F4-T11/T13): escolhe o arquivo, mostra a prévia (dry_run) e
// só grava depois da confirmação. Erros do servidor (problem+json) aparecem com a causa.
import { useEffect, useRef, useState } from 'react';

import type { components } from '@/api/schema';
import { useToast } from '@/components/Toaster';
import { uploadFile } from '@/features/production/scenes/UploadClip';
import { t } from '@/lib/i18n';
import { ProblemError } from '@/lib/problem';

type ImportOut = components['schemas']['RevenueImportOut'];

export const MAX_CSV_BYTES = 5 * 1024 * 1024;

function openDialog(dialog: HTMLDialogElement) {
  if (typeof dialog.showModal === 'function') dialog.showModal();
  else dialog.setAttribute('open', '');
}

function closeDialog(dialog: HTMLDialogElement) {
  if (typeof dialog.close === 'function') {
    if (dialog.open) dialog.close();
  } else {
    dialog.removeAttribute('open');
  }
}

function problemText(error: unknown): string {
  if (error instanceof ProblemError) {
    const detail = (error.problem as { detail?: unknown } | null)?.detail;
    return typeof detail === 'string' && detail ? `${error.message}: ${detail}` : error.message;
  }
  return t('problem.generic');
}

export function ImportCsvDialog({
  projectId,
  onImported,
  onCancel,
}: {
  projectId: string;
  onImported: () => void;
  onCancel: () => void;
}) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const onCancelRef = useRef(onCancel);
  useEffect(() => {
    onCancelRef.current = onCancel;
  });
  const toast = useToast();
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<ImportOut | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const path = `/api/v1/projects/${projectId}/revenue/imports`;

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    const opener = document.activeElement as HTMLElement | null;
    const handleClose = () => {
      onCancelRef.current();
    };
    dialog.addEventListener('close', handleClose);
    openDialog(dialog);
    return () => {
      dialog.removeEventListener('close', handleClose);
      closeDialog(dialog);
      opener?.focus();
    };
  }, []);

  async function choose(picked: File | undefined) {
    setPreview(null);
    setError(null);
    setFile(null);
    if (!picked) return;
    if (!picked.name.toLowerCase().endsWith('.csv')) {
      setError(t('revenue.import.notCsv'));
      return;
    }
    if (picked.size > MAX_CSV_BYTES) {
      setError(t('revenue.import.tooLarge'));
      return;
    }
    setFile(picked);
    setBusy(true);
    try {
      setPreview((await uploadFile(`${path}?dry_run=true`, picked, () => undefined)) as ImportOut);
    } catch (caught) {
      setError(problemText(caught));
    } finally {
      setBusy(false);
    }
  }

  async function confirm() {
    if (!file) return;
    setError(null);
    setBusy(true);
    try {
      const result = (await uploadFile(path, file, () => undefined)) as ImportOut;
      toast.show(
        t('revenue.import.done')
          .replace('{inserted}', String(result.inserted))
          .replace('{updated}', String(result.updated)),
        'success',
      );
      onImported();
    } catch (caught) {
      setError(problemText(caught));
      setBusy(false);
    }
  }

  const nothingToWrite = preview !== null && preview.inserted + preview.updated === 0;

  return (
    <dialog
      ref={dialogRef}
      aria-labelledby="revenue-import-title"
      className="m-auto flex max-h-[calc(100dvh-2rem)] w-[min(42rem,calc(100vw-2rem))] flex-col gap-3 overflow-y-auto rounded-[var(--radius-card)] border border-border bg-surface p-4 text-text backdrop:bg-scrim"
    >
      <h2 id="revenue-import-title" className="text-base font-semibold text-text">
        {t('revenue.import.title')}
      </h2>
      <p className="text-sm text-muted">{t('revenue.import.intro')}</p>
      <label className="flex flex-col gap-1 text-sm text-text">
        {t('revenue.import.file')}
        <input
          type="file"
          accept=".csv,text/csv"
          disabled={busy}
          onChange={(event) => {
            void choose(event.target.files?.[0]);
          }}
          className="rounded-[var(--radius-control)] border border-border bg-bg px-2 py-1"
        />
      </label>

      <div aria-live="polite" className="flex flex-col gap-2 text-sm">
        {busy && preview === null ? (
          <p role="status" className="text-muted">
            {t('revenue.import.checking')}
          </p>
        ) : null}
        {preview ? (
          <div className="flex flex-col gap-2">
            <p className="text-text">
              {t('revenue.import.summary')
                .replace('{rows}', String(preview.rows))
                .replace('{inserted}', String(preview.inserted))
                .replace('{updated}', String(preview.updated))
                .replace('{unchanged}', String(preview.unchanged))}
            </p>
            {preview.ignored_columns.length > 0 ? (
              <p className="text-muted">
                {t('revenue.import.ignoredColumns')}: {preview.ignored_columns.join(', ')}
              </p>
            ) : null}
            {preview.warnings.length > 0 ? (
              <ul className="list-disc pl-5 text-warning-fg">
                {preview.warnings.map((warning) => (
                  <li key={warning}>{warning}</li>
                ))}
              </ul>
            ) : null}
            {nothingToWrite ? <p className="text-muted">{t('revenue.import.nothing')}</p> : null}
          </div>
        ) : null}
      </div>
      {error ? (
        <p role="alert" className="text-sm text-danger-fg">
          {error}
        </p>
      ) : null}

      <div className="flex justify-end gap-2">
        <button
          type="button"
          onClick={onCancel}
          className="rounded-[var(--radius-control)] border border-border bg-surface px-3 py-1 text-sm text-text"
        >
          {t('revenue.entry.cancel')}
        </button>
        <button
          type="button"
          disabled={busy || preview === null || nothingToWrite}
          onClick={() => {
            void confirm();
          }}
          className="rounded-[var(--radius-control)] bg-accent px-3 py-1 text-sm text-accent-fg disabled:opacity-50"
        >
          {t('revenue.import.confirm')}
        </button>
      </div>
    </dialog>
  );
}
