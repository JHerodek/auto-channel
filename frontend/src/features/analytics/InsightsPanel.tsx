import { useState } from 'react';

import { api } from '@/api/client';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { EmptyState } from '@/components/EmptyState';

const BASE = '/api/v1/projects/{project_id}/insights';

export interface InsightItem {
  index: number;
  finding: string;
  evidence: string[];
  recommendation: string;
  prompt_instruction: string;
}

export interface InsightReport {
  id: string;
  period: string;
  created_at: string;
  applied: boolean;
  applied_index: number | null;
  discarded: number;
  insights: InsightItem[];
}

interface InsightsPanelProps {
  projectId: string;
  reports: InsightReport[];
}

/**
 * Insights da IA (UI-UX §4.7). "Aplicar ao prompt" cria uma nova versão do roteiro; o diálogo
 * mostra o texto exato que entra no prompt antes de confirmar. Cada aplicação pode ser desfeita.
 */
export function InsightsPanel({ projectId, reports }: InsightsPanelProps) {
  const [pending, setPending] = useState<{ reportId: string; item: InsightItem } | null>(null);
  const apply = api.useMutation('post', `${BASE}/{report_id}/actions/apply`);
  const revert = api.useMutation('post', `${BASE}/{report_id}/actions/revert`);
  const generate = api.useMutation('post', `${BASE}/actions/generate`);
  const [message, setMessage] = useState<string | null>(null);

  const confirmApply = async () => {
    if (!pending) return;
    try {
      await apply.mutateAsync({
        params: { path: { project_id: projectId, report_id: pending.reportId } },
        body: { index: pending.item.index },
      });
      setMessage('Diretriz aplicada: nova versão do roteiro criada.');
    } catch {
      setMessage('Não foi possível aplicar a diretriz. Tente de novo.');
    } finally {
      setPending(null);
    }
  };

  const undo = async (reportId: string) => {
    try {
      await revert.mutateAsync({
        params: { path: { project_id: projectId, report_id: reportId } },
      });
      setMessage('Diretriz desfeita: a versão anterior do roteiro voltou a ser usada.');
    } catch {
      setMessage('Não foi possível desfazer a diretriz.');
    }
  };

  return (
    <section aria-labelledby="insights-titulo" className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 id="insights-titulo" className="text-lg font-semibold text-text">
          Insights da IA
        </h2>
        <button
          type="button"
          onClick={() => {
            void generate.mutateAsync({ params: { path: { project_id: projectId } } });
          }}
          className="rounded-[var(--radius-control)] border border-border px-3 py-1 text-text"
        >
          Gerar insights
        </button>
      </div>
      {message ? (
        <p role="status" className="text-sm text-muted">
          {message}
        </p>
      ) : null}

      {reports.length === 0 ? (
        <EmptyState
          title="Nenhum insight ainda"
          description="Os insights são gerados quando há curva de retenção do vídeo a partir de 7 dias."
        />
      ) : (
        reports.map((report) => (
          <article
            key={report.id}
            aria-label={`Relatório de ${report.created_at.slice(0, 10)}`}
            className="flex flex-col gap-3"
          >
            {report.insights.map((item) => {
              const isApplied = report.applied && report.applied_index === item.index;
              return (
                <div
                  key={`${report.id}-${String(item.index)}`}
                  className="flex flex-col gap-2 rounded-[var(--radius-card)] border border-border bg-surface p-4"
                >
                  <p className="font-semibold text-text">{item.finding}</p>
                  <ul className="list-disc pl-5 text-sm text-muted">
                    {item.evidence.map((line) => (
                      <li key={line}>{line}</li>
                    ))}
                  </ul>
                  <p className="text-sm text-text">{item.recommendation}</p>
                  <div className="flex flex-wrap items-center gap-2">
                    {isApplied ? (
                      <>
                        <span className="rounded-full bg-surface-2 px-2 py-0.5 text-xs text-success-fg">
                          Aplicado
                        </span>
                        <button
                          type="button"
                          onClick={() => void undo(report.id)}
                          className="text-sm text-accent-fg underline"
                        >
                          Desfazer
                        </button>
                      </>
                    ) : (
                      <button
                        type="button"
                        disabled={report.applied}
                        onClick={() => {
                          setPending({ reportId: report.id, item });
                        }}
                        className="rounded-[var(--radius-control)] bg-accent px-3 py-1 text-on-accent disabled:opacity-50"
                      >
                        Aplicar ao prompt
                      </button>
                    )}
                  </div>
                </div>
              );
            })}
          </article>
        ))
      )}

      <ConfirmDialog
        open={pending !== null}
        title="Aplicar ao prompt de roteiro?"
        description={
          <span>
            Esta diretriz será acrescentada ao prompt de roteiro do projeto, em uma nova versão:
            <q className="block pt-2 text-text">{pending?.item.prompt_instruction ?? ''}</q>
          </span>
        }
        confirmLabel="Aplicar"
        onConfirm={() => void confirmApply()}
        onCancel={() => {
          setPending(null);
        }}
      />
    </section>
  );
}
