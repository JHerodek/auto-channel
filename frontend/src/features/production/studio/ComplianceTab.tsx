// Aba Conformidade do Estúdio (F1-T26b): itens com texto e ícone, respostas do usuário e aprovação final.
import { useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';

import { api } from '@/api/client';
import { t } from '@/lib/i18n';

import { FinalApproval } from './FinalApproval';

const COMPLIANCE_PATH = '/api/v1/projects/{project_id}/productions/{production_id}/compliance';
const ANSWERS_PATH = '/api/v1/projects/{project_id}/productions/{production_id}/compliance/answers';

interface ComplianceTabProps {
  projectId: string;
  productionId: string;
  timeZone: string;
  allowedActions: string[];
}

interface StatusView {
  text: string;
  icon: string;
  tone: string;
}

const STATUS_VIEW: Record<string, StatusView> = {
  ok: { text: 'studio.compliance.ok', icon: '✓', tone: 'text-success-fg' },
  warn: { text: 'studio.compliance.warn', icon: '!', tone: 'text-warning-fg' },
  fail: { text: 'studio.compliance.fail', icon: '✕', tone: 'text-danger-fg' },
};
const FALLBACK_VIEW: StatusView = STATUS_VIEW.warn ?? {
  text: 'studio.compliance.warn',
  icon: '!',
  tone: 'text-warning-fg',
};

export function ComplianceTab({
  projectId,
  productionId,
  timeZone,
  allowedActions,
}: ComplianceTabProps) {
  const path = { project_id: projectId, production_id: productionId };
  const enabled = projectId !== '' && productionId !== '';
  const queryClient = useQueryClient();
  const report = api.useQuery(
    'get',
    COMPLIANCE_PATH,
    { params: { path } },
    { enabled, retry: false },
  );
  const answers = api.useMutation('put', ANSWERS_PATH, {
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['get', COMPLIANCE_PATH] }),
  });
  const [draft, setDraft] = useState({
    synthetic_content: false,
    synthetic_reviewed: false,
    made_for_kids: false,
    kids_reviewed: false,
  });

  const items = report.data?.items ?? [];

  return (
    <div className="flex flex-col gap-8">
      <section aria-labelledby="compliance-items" className="flex flex-col gap-2">
        <h2 id="compliance-items" className="text-lg font-medium text-text">
          {t('studio.compliance.title')}
        </h2>
        <ul className="flex flex-col gap-2">
          {items.map((item) => {
            const label = STATUS_VIEW[item.status] ?? FALLBACK_VIEW;
            return (
              <li key={item.code} className="flex items-start gap-2 text-sm">
                <span aria-hidden="true" className={`font-semibold ${label.tone}`}>
                  {label.icon}
                </span>
                <span className={`font-medium ${label.tone}`}>{t(label.text)}</span>
                <span className="text-text">{item.message}</span>
              </li>
            );
          })}
        </ul>
      </section>

      <form
        className="flex max-w-2xl flex-col gap-3"
        onSubmit={(event) => {
          event.preventDefault();
          answers.mutate({ params: { path }, body: draft });
        }}
      >
        <fieldset className="flex flex-col gap-2 text-sm text-text">
          <legend className="mb-1 font-medium">{t('studio.compliance.answers')}</legend>
          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              checked={draft.synthetic_content}
              onChange={(event) => {
                setDraft({ ...draft, synthetic_content: event.target.checked });
              }}
            />
            {t('studio.compliance.syntheticQuestion')}
          </label>
          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              checked={draft.synthetic_reviewed}
              onChange={(event) => {
                setDraft({ ...draft, synthetic_reviewed: event.target.checked });
              }}
            />
            {t('studio.compliance.syntheticReviewed')}
          </label>
          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              checked={draft.made_for_kids}
              onChange={(event) => {
                setDraft({ ...draft, made_for_kids: event.target.checked });
              }}
            />
            {t('studio.compliance.kidsQuestion')}
          </label>
          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              checked={draft.kids_reviewed}
              onChange={(event) => {
                setDraft({ ...draft, kids_reviewed: event.target.checked });
              }}
            />
            {t('studio.compliance.kidsReviewed')}
          </label>
        </fieldset>
        {answers.isError ? (
          <p role="alert" className="text-sm text-danger-fg">
            {t('studio.compliance.saveFailed')}
          </p>
        ) : null}
        <div>
          <button
            type="submit"
            disabled={answers.isPending}
            className="rounded-md border border-border px-3 py-1.5 text-sm text-text disabled:opacity-50"
          >
            {t('studio.compliance.saveAnswers')}
          </button>
        </div>
      </form>

      <FinalApproval
        projectId={projectId}
        productionId={productionId}
        timeZone={timeZone}
        allowedActions={allowedActions}
        blocking={report.data?.blocking ?? true}
      />
    </div>
  );
}
