import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';

import { api, fetchClient } from '@/api/client';
import { InheritedField } from '@/components/InheritedField';
import type { SettingOrigin } from '@/components/InheritedField';
import { QueryError } from '@/components/QueryError';
import { t } from '@/lib/i18n';
import { problemMessage, throwIfProblem } from '@/lib/problem';

import { convertDraft, toDraftValue } from './draft';
import type { Draft, Values } from './draft';
import { FieldInput, fieldLabel } from './FieldInput';
import { optionsFor } from './fieldOptions';
import { resolvedValues } from './NamespaceForm';

/**
 * Configurações do projeto com herança por campo (F0-T18b). O PUT envia só as sobrescritas:
 * o que não está sobrescrito continua herdado do global (a camada inteira é substituída).
 * Os valores voltam ao tipo original (número, booleano, texto) antes de ir para o servidor.
 */
export function ProjectNamespaceForm({
  projectId,
  namespace,
  title,
}: {
  projectId: string;
  namespace: string;
  title: string;
}) {
  const queryClient = useQueryClient();
  const query = api.useQuery('get', '/api/v1/projects/{project_id}/settings/{namespace}', {
    params: { path: { project_id: projectId, namespace }, query: { resolved: true } },
  });
  const [overrides, setOverrides] = useState<Draft | null>(null);
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [feedback, setFeedback] = useState<{ kind: 'ok' | 'error'; text: string } | null>(null);

  const save = useMutation({
    mutationFn: async (body: Values) => {
      const { error } = await fetchClient.PUT(
        '/api/v1/projects/{project_id}/settings/{namespace}',
        {
          params: { path: { project_id: projectId, namespace } },
          body,
        },
      );
      throwIfProblem(error);
    },
    onSuccess: async () => {
      setFeedback({ kind: 'ok', text: t('settings.saved') });
      await queryClient.invalidateQueries({
        queryKey: ['get', '/api/v1/projects/{project_id}/settings/{namespace}'],
      });
    },
    onError: (error: unknown) => {
      setFeedback({ kind: 'error', text: problemMessage(error) ?? t('settings.saveError') });
    },
  });

  if (query.isPending) return <p className="text-sm text-muted">{t('app.loading')}</p>;
  if (query.isError) {
    return (
      <QueryError
        message={problemMessage(query.error) ?? t('settings.loadError')}
        onRetry={() => void query.refetch()}
      />
    );
  }
  const { values, origins } = resolvedValues(query.data);
  const current: Draft = overrides ?? pickOverrides(values, origins);

  function onSubmit() {
    const { payload, errors } = convertDraft(values, current);
    setFieldErrors(errors);
    setFeedback(null);
    if (Object.keys(errors).length > 0) return;
    save.mutate(payload);
  }

  return (
    <form
      noValidate
      className="max-w-xl space-y-4"
      onSubmit={(event) => {
        event.preventDefault();
        onSubmit();
      }}
    >
      <h1 className="text-lg font-semibold">{title}</h1>
      {Object.keys(values).map((key) => {
        const overridden = key in current;
        const origin = (origins[key] ?? 'global') as SettingOrigin;
        return (
          <InheritedField
            key={key}
            label={fieldLabel(key)}
            origin={origin}
            overridden={overridden}
            onOverride={() => {
              setOverrides({ ...current, [key]: toDraftValue(values[key]) });
            }}
            onRestore={() => {
              setOverrides(Object.fromEntries(Object.entries(current).filter(([k]) => k !== key)));
            }}
          >
            <FieldInput
              id={`${namespace}-${key}`}
              name={key}
              reference={values[key]}
              value={overridden ? (current[key] as string | boolean) : toDraftValue(values[key])}
              onChange={(next) => {
                setOverrides({ ...current, [key]: next });
              }}
              error={fieldErrors[key]}
              showLabel={false}
              options={optionsFor(namespace, key)}
            />
          </InheritedField>
        );
      })}
      <div className="flex items-center gap-3">
        <button
          type="submit"
          disabled={save.isPending}
          className="rounded-[var(--radius-control)] bg-accent px-4 py-2 text-sm font-semibold text-on-accent disabled:opacity-50"
        >
          {t('settings.save')}
        </button>
        <p
          role={feedback?.kind === 'error' ? 'alert' : 'status'}
          aria-live="polite"
          className={`text-sm ${feedback?.kind === 'error' ? 'text-danger-fg' : 'text-muted'}`}
        >
          {feedback?.text}
        </p>
      </div>
    </form>
  );
}

/** Sobrescritas atuais: os campos cuja origem é o próprio projeto. */
function pickOverrides(values: Values, origins: Record<string, string>): Draft {
  const result: Draft = {};
  for (const key of Object.keys(values)) {
    if (origins[key] === 'project') result[key] = toDraftValue(values[key]);
  }
  return result;
}
