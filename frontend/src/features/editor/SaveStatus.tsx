// Indicador de salvamento (F3-T16b passo 4): o servidor salva a cada operação; mostra a versão
// e, num detalhe, a lista de versões salvas (`GET versions`).
import { t } from '@/lib/i18n';

export interface SavedVersion {
  version: number;
  is_current: boolean;
  created_at: string;
}

interface SaveStatusProps {
  version: number | null;
  saving: boolean;
  error: string | null;
  versions?: SavedVersion[] | undefined;
}

function formatWhen(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' });
}

export function SaveStatus({ version, saving, error, versions }: SaveStatusProps) {
  let text = t('editor.save.loading');
  if (error !== null) text = error;
  else if (saving) text = t('editor.save.saving');
  else if (version !== null)
    text = `${t('editor.save.saved')} · ${t('editor.save.version')} ${String(version)}`;
  const list = versions ?? [];
  return (
    <div className="flex flex-wrap items-center gap-3">
      <p
        aria-live="polite"
        role="status"
        className={`text-xs ${error !== null ? 'text-danger-fg' : 'text-muted'}`}
      >
        {text}
      </p>
      {list.length > 0 ? (
        <details className="text-xs text-muted">
          <summary className="cursor-pointer focus-visible:ring-2 focus-visible:ring-accent focus-visible:outline-none">
            {t('editor.save.versions')} ({list.length})
          </summary>
          <ol className="mt-1 flex flex-col gap-0.5" data-testid="version-list">
            {list.map((item) => (
              <li key={item.version}>
                {t('editor.save.version')} {item.version} · {formatWhen(item.created_at)}
                {item.is_current ? ` · ${t('editor.save.current')}` : ''}
              </li>
            ))}
          </ol>
        </details>
      ) : null}
    </div>
  );
}
