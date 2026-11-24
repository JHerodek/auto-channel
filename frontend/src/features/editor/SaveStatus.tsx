// Indicador de salvamento (F3-T16b passo 4): o servidor salva a cada operação; mostra a versão.
import { t } from '@/lib/i18n';

export function SaveStatus({
  version,
  saving,
  error,
}: {
  version: number | null;
  saving: boolean;
  error: string | null;
}) {
  let text = t('editor.save.loading');
  if (error !== null) text = error;
  else if (saving) text = t('editor.save.saving');
  else if (version !== null)
    text = `${t('editor.save.saved')} · ${t('editor.save.version')} ${String(version)}`;
  return (
    <p
      aria-live="polite"
      role="status"
      className={`text-xs ${error !== null ? 'text-danger-fg' : 'text-muted'}`}
    >
      {text}
    </p>
  );
}
