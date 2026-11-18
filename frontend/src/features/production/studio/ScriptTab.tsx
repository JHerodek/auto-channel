// Aba Roteiro do Estúdio (F1-T26a): cenas editáveis, guardrails, versões e aprovação.
import { useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';

import { api } from '@/api/client';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { EmptyState } from '@/components/EmptyState';
import { t } from '@/lib/i18n';

const SCRIPT_PATH = '/api/v1/projects/{project_id}/productions/{production_id}/script';
const SCRIPTS_PATH = '/api/v1/projects/{project_id}/productions/{production_id}/scripts';
const ACTION_PATH = '/api/v1/projects/{project_id}/productions/{production_id}/actions/{action}';
const PRODUCTION_PATH = '/api/v1/projects/{project_id}/productions/{production_id}';

interface ScriptTabProps {
  projectId: string;
  productionId: string;
  allowedActions: string[];
}

interface Finding {
  rule: string;
  suggestion: string;
  scene_position: number | null;
}

interface SceneDraft {
  narration_text: string;
  caption_text: string;
}

const SEVERITY_LABEL: Record<string, string> = {
  none: 'studio.script.severity.none',
  warning: 'studio.script.severity.warning',
  blocking: 'studio.script.severity.blocking',
};

/** Texto e cor juntos: o estado nunca depende só da cor (acessibilidade). */
function SeverityBadge({ severity }: { severity: string }) {
  const tone =
    severity === 'blocking'
      ? 'border-danger text-danger-fg'
      : severity === 'warning'
        ? 'border-warning text-warning-fg'
        : 'border-border text-muted';
  return (
    <span className={`rounded-md border px-2 py-0.5 text-sm ${tone}`}>
      {t(SEVERITY_LABEL[severity] ?? 'studio.script.severity.none')}
    </span>
  );
}

export function ScriptTab({ projectId, productionId, allowedActions }: ScriptTabProps) {
  const path = { project_id: projectId, production_id: productionId };
  const enabled = projectId !== '' && productionId !== '';
  const script = api.useQuery(
    'get',
    SCRIPT_PATH,
    { params: { path } },
    {
      enabled,
      retry: false,
      // O relatório de guardrails é calculado pela fila e a API não avisa quando fica pronto:
      // enquanto ele não existe, a aba pergunta de novo.
      refetchInterval: (query) => (query.state.data?.guardrail_report == null ? 1000 : false),
    },
  );
  const history = api.useQuery('get', SCRIPTS_PATH, { params: { path } }, { enabled });
  const queryClient = useQueryClient();
  const save = api.useMutation('put', SCRIPT_PATH, {
    onSuccess: async () => {
      // A nova versão vira a atual: recarrega roteiro, histórico e ações da produção.
      setDrafts({});
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['get', SCRIPT_PATH] }),
        queryClient.invalidateQueries({ queryKey: ['get', SCRIPTS_PATH] }),
        queryClient.invalidateQueries({ queryKey: ['get', PRODUCTION_PATH] }),
      ]);
    },
  });
  // Aprovar ou regenerar muda o estado da produção: o cabeçalho e as ações precisam se atualizar.
  const act = api.useMutation('post', ACTION_PATH, {
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['get', PRODUCTION_PATH] }),
  });
  const [drafts, setDrafts] = useState<Record<number, SceneDraft>>({});
  const [confirmRegenerate, setConfirmRegenerate] = useState(false);

  if (script.isError) return <EmptyState title={t('studio.script.empty')} />;
  const data = script.data;
  if (data === undefined) return <p className="text-muted">{t('studio.loading')}</p>;

  const report = data.guardrail_report ?? { severity: 'none', findings: [] };
  const severity = String(report.severity);
  const findings: Finding[] = Array.isArray(report.findings) ? (report.findings as Finding[]) : [];
  const blocking = severity === 'blocking';
  const approvable = allowedActions.includes('approve-script');
  // Aprovar com edição não salva aprovaria a versão antiga e perderia o texto na tela.
  const dirty = Object.keys(drafts).length > 0;
  const approveDisabledReason = dirty
    ? t('studio.script.unsaved')
    : blocking
      ? t('studio.script.blocked')
      : data.guardrail_report == null
        ? t('studio.script.pending')
        : !approvable
          ? t('studio.script.notApprovable')
          : null;
  const content = data.content as Record<string, unknown>;
  const textOf = (key: string): string => (typeof content[key] === 'string' ? content[key] : '');

  const draftOf = (position: number, fallback: SceneDraft): SceneDraft =>
    drafts[position] ?? fallback;

  const onSave = () => {
    save.mutate({
      params: { path },
      body: {
        hook: textOf('hook'),
        summary: textOf('summary'),
        cta: textOf('cta'),
        disclaimer: textOf('disclaimer'),
        scenes: data.scenes.map((scene) => {
          const draft = draftOf(scene.position, scene);
          return {
            section: scene.section,
            narration_text: draft.narration_text,
            caption_text: draft.caption_text,
            visual_query_en: scene.visual_query_en,
            target_duration_s: scene.target_duration_s,
          };
        }),
      },
    });
  };

  return (
    <div className="flex flex-col gap-6">
      <section aria-labelledby="guardrails-title" className="flex flex-col gap-2">
        <div className="flex flex-wrap items-center gap-3">
          <h2 id="guardrails-title" className="text-lg font-medium text-text">
            {t('studio.script.guardrails')}
          </h2>
          <SeverityBadge severity={severity} />
        </div>
        {findings.length > 0 ? (
          <ul className="flex flex-col gap-1 text-sm">
            {findings.map((finding, index) => (
              <li key={`${finding.rule}-${String(index)}`}>
                <span className="text-text">{finding.suggestion}</span>
                {finding.scene_position !== null ? (
                  <button
                    type="button"
                    className="ml-2 text-accent underline"
                    onClick={() => {
                      document.getElementById(`scene-${String(finding.scene_position)}`)?.focus();
                    }}
                  >
                    {t('studio.script.goToScene')} {finding.scene_position + 1}
                  </button>
                ) : null}
              </li>
            ))}
          </ul>
        ) : null}
      </section>

      <ol className="flex flex-col gap-4">
        {data.scenes.map((scene) => {
          const draft = draftOf(scene.position, scene);
          return (
            <li
              key={scene.position}
              className="flex flex-col gap-2 rounded-[var(--radius-card)] border border-border bg-surface p-4"
            >
              <h3 className="text-sm font-medium text-muted">
                {t('studio.script.scene')} {scene.position + 1} · {scene.section}
              </h3>
              <label className="flex flex-col gap-1 text-sm text-muted">
                {t('studio.script.narration')}
                <textarea
                  id={`scene-${String(scene.position)}`}
                  value={draft.narration_text}
                  rows={3}
                  onChange={(event) => {
                    setDrafts((current) => ({
                      ...current,
                      [scene.position]: { ...draft, narration_text: event.target.value },
                    }));
                  }}
                  className="rounded-md border border-border bg-bg p-2 text-text"
                />
              </label>
              <label className="flex flex-col gap-1 text-sm text-muted">
                {t('studio.script.caption')}
                <input
                  value={draft.caption_text}
                  onChange={(event) => {
                    setDrafts((current) => ({
                      ...current,
                      [scene.position]: { ...draft, caption_text: event.target.value },
                    }));
                  }}
                  className="rounded-md border border-border bg-bg p-2 text-text"
                />
              </label>
            </li>
          );
        })}
      </ol>

      <div className="flex flex-wrap items-center gap-3">
        <button
          type="button"
          onClick={onSave}
          disabled={save.isPending || Object.keys(drafts).length === 0}
          className="rounded-md bg-accent px-3 py-1.5 text-sm text-on-accent disabled:opacity-50"
        >
          {t('studio.script.save')}
        </button>
        <button
          type="button"
          onClick={() => {
            setConfirmRegenerate(true);
          }}
          className="rounded-md border border-border px-3 py-1.5 text-sm text-text"
        >
          {t('studio.action.regenerate-script')}
        </button>
        <button
          type="button"
          disabled={approveDisabledReason !== null || act.isPending}
          aria-describedby={approveDisabledReason ? 'approve-reason' : undefined}
          onClick={() => {
            act.mutate({ params: { path: { ...path, action: 'approve-script' } } });
          }}
          className="rounded-md bg-accent px-3 py-1.5 text-sm text-on-accent disabled:opacity-50"
        >
          {t('studio.action.approve-script')}
        </button>
        {approveDisabledReason ? (
          <p id="approve-reason" className="text-sm text-muted">
            {approveDisabledReason}
          </p>
        ) : null}
      </div>
      {save.isSuccess ? (
        <p role="status" className="text-sm text-muted">
          {t('studio.script.saved')}
        </p>
      ) : null}
      {save.isError ? (
        <p role="alert" className="text-sm text-danger-fg">
          {t('studio.script.saveFailed')}
        </p>
      ) : null}

      <ConfirmDialog
        open={confirmRegenerate}
        title={t('studio.script.regenerateTitle')}
        description={t('studio.script.regenerateDescription')}
        confirmLabel={t('studio.action.regenerate-script')}
        onCancel={() => {
          setConfirmRegenerate(false);
        }}
        onConfirm={() => {
          setConfirmRegenerate(false);
          setDrafts({});
          act.mutate({ params: { path: { ...path, action: 'regenerate-script' } } });
        }}
      />

      <section aria-labelledby="versions-title" className="flex flex-col gap-2">
        <h2 id="versions-title" className="text-lg font-medium text-text">
          {t('studio.script.history')}
        </h2>
        <ul className="flex flex-col gap-1 text-sm text-muted">
          {(history.data ?? []).map((version) => (
            <li key={version.id}>
              {t('studio.script.version')} {version.version} · {version.model}
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
