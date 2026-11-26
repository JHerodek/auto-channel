// "Renderizar versão editada" (ADR-019): gera o vídeo final a partir do rascunho do editor.
// Agendar e exportar ficam recusados enquanto houver edição sem render.
import { api } from '@/api/client';
import { t } from '@/lib/i18n';
import { problemMessage } from '@/lib/problem';

interface Props {
  projectId: string;
  productionId: string;
  /** Versão do rascunho que está na tela; o servidor recusa (409) se já mudou. */
  baseVersion: number | null;
}

export function RenderEditedButton({ projectId, productionId, baseVersion }: Props) {
  const render = api.useMutation(
    'post',
    '/api/v1/projects/{project_id}/productions/{production_id}/timeline/actions/render',
  );
  const errorText = render.isError
    ? (problemMessage(render.error) ?? t('editor.renderEdited.failed'))
    : null;
  return (
    <div className="flex flex-col gap-1">
      <button
        type="button"
        disabled={render.isPending || baseVersion === null}
        aria-busy={render.isPending}
        className="rounded-[var(--radius-control)] border border-border px-3 py-1.5 text-sm text-text disabled:opacity-50"
        onClick={() => {
          if (baseVersion === null) return;
          render.mutate({
            params: { path: { project_id: projectId, production_id: productionId } },
            body: { base_version: baseVersion },
          });
        }}
      >
        {t('editor.renderEdited.render')}
      </button>
      <p className="text-xs text-muted">{t('editor.renderEdited.note')}</p>
      {render.isSuccess && (
        <p role="status" className="text-sm text-text">
          {t('editor.renderEdited.queued')}
        </p>
      )}
      {errorText && (
        <p role="alert" className="text-sm text-danger-fg">
          {errorText}
        </p>
      )}
    </div>
  );
}
