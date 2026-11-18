import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';

import { api, fetchClient } from '@/api/client';
import { QueryError } from '@/components/QueryError';
import { t } from '@/lib/i18n';
import { ProblemError, problemMessage, throwIfProblem } from '@/lib/problem';

import { convertDraft, toDraftValue } from './draft';
import type { Draft, Values } from './draft';
import { FieldInput } from './FieldInput';
import { optionsFor } from './fieldOptions';

/** O GET com `resolved=true` devolve `values` e `origins`; o tipo gerado é uma união, então lê-se aqui. */
export function resolvedValues(data: unknown): { values: Values; origins: Record<string, string> } {
  const body = data as { values?: Values; origins?: Record<string, string> } | undefined;
  return { values: body?.values ?? {}, origins: body?.origins ?? {} };
}

interface ProblemErrors {
  title?: string;
  errors?: { loc?: unknown[]; msg?: string; field?: string; message?: string }[];
}

/**
 * Formulário de um namespace de configuração global (F0-T18a). O PUT substitui a camada global
 * inteira, então o corpo leva só o que já era global e o que o usuário mudou: os padrões do
 * sistema continuam sendo do sistema (senão salvar uma temperatura congelaria todos os outros).
 */
export function NamespaceForm({ namespace, title }: { namespace: string; title: string }) {
  const queryClient = useQueryClient();
  const query = api.useQuery('get', '/api/v1/settings/{namespace}', {
    params: { path: { namespace }, query: { resolved: true } },
  });
  const [draft, setDraft] = useState<Draft>({});
  const [restored, setRestored] = useState<Set<string>>(new Set());
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [saved, setSaved] = useState(false);
  const [problem, setProblem] = useState<ProblemErrors | null>(null);

  const save = useMutation({
    mutationFn: async (body: Values) => {
      const { data, error } = await fetchClient.PUT('/api/v1/settings/{namespace}', {
        params: { path: { namespace } },
        body,
      });
      throwIfProblem(error);
      return data;
    },
    onSuccess: async () => {
      setSaved(true);
      setProblem(null);
      setDraft({});
      setRestored(new Set());
      await queryClient.invalidateQueries({ queryKey: ['get', '/api/v1/settings/{namespace}'] });
    },
    onError: (error: unknown) => {
      setSaved(false);
      // O erro chega como ProblemError: o corpo original (com `errors[]`) fica em `.problem`.
      setProblem(
        error instanceof ProblemError
          ? (error.problem as ProblemErrors)
          : { title: problemMessage(error) ?? t('settings.saveError') },
      );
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

  function update(key: string, value: string | boolean) {
    setDraft({ ...draft, [key]: value });
    setSaved(false);
  }

  function restoreDefault(key: string) {
    setDraft(Object.fromEntries(Object.entries(draft).filter(([name]) => name !== key)));
    setRestored(new Set(restored).add(key));
    setSaved(false);
  }

  function onSubmit() {
    const { payload, errors } = convertDraft(values, draft);
    setFieldErrors(errors);
    if (Object.keys(errors).length > 0) return;
    const layer: Values = {};
    for (const key of Object.keys(values)) {
      if (origins[key] === 'global' && !restored.has(key)) layer[key] = values[key];
    }
    save.mutate({ ...layer, ...payload });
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
      {Object.entries(values).map(([key, value]) => {
        const id = `${namespace}-${key}`;
        const willRestore = restored.has(key);
        return (
          <div key={key} className="space-y-1">
            <FieldInput
              id={id}
              name={key}
              reference={value}
              value={key in draft ? (draft[key] as string | boolean) : toDraftValue(value)}
              onChange={(next) => {
                update(key, next);
              }}
              disabled={willRestore}
              error={fieldErrors[key]}
              options={optionsFor(namespace, key)}
            />
            {origins[key] === 'global' && (
              <p className="text-xs text-muted">
                {willRestore ? (
                  t('settings.willRestore')
                ) : (
                  <button
                    type="button"
                    onClick={() => {
                      restoreDefault(key);
                    }}
                    className="underline"
                  >
                    {t('settings.restoreDefault')}
                  </button>
                )}
              </p>
            )}
          </div>
        );
      })}
      {problem?.errors?.map((item, index) => (
        <p key={index} role="alert" className="text-sm text-danger-fg">
          {item.msg ?? item.message ?? problem.title}
        </p>
      ))}
      {problem && !problem.errors?.length && (
        <p role="alert" className="text-sm text-danger-fg">
          {problem.title ?? t('settings.saveError')}
        </p>
      )}
      <div className="flex items-center gap-3">
        <button
          type="submit"
          disabled={save.isPending}
          className="rounded-[var(--radius-control)] bg-accent px-4 py-2 text-sm font-semibold text-on-accent disabled:opacity-50"
        >
          {t('settings.save')}
        </button>
        <p aria-live="polite" className="text-sm text-muted">
          {saved ? t('settings.saved') : ''}
        </p>
      </div>
    </form>
  );
}
