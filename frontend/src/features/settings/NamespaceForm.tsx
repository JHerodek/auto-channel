import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';

import { api, fetchClient } from '@/api/client';
import { t } from '@/lib/i18n';
import { ProblemError, throwIfProblem } from '@/lib/problem';
import { valueText } from '@/lib/text';

type Values = Record<string, unknown>;

/** O GET com `resolved=true` devolve `values` e `origins`; o tipo gerado é uma união, então lê-se aqui. */
export function resolvedValues(data: unknown): { values: Values; origins: Record<string, string> } {
  const body = data as { values?: Values; origins?: Record<string, string> } | undefined;
  return { values: body?.values ?? {}, origins: body?.origins ?? {} };
}

interface ProblemErrors {
  title?: string;
  errors?: { loc?: unknown[]; msg?: string; field?: string; message?: string }[];
}

function fieldLabel(key: string): string {
  return t(`settings.field.${key}`) === `settings.field.${key}` ? key : t(`settings.field.${key}`);
}

/**
 * Formulário genérico de um namespace de configuração (F0-T18a). Lê o valor resolvido e salva
 * a camada inteira: o PUT substitui a camada do escopo (ver F0-T12).
 */
export function NamespaceForm({ namespace, title }: { namespace: string; title: string }) {
  const queryClient = useQueryClient();
  const query = api.useQuery('get', '/api/v1/settings/{namespace}', {
    params: { path: { namespace }, query: { resolved: true } },
  });
  const [draft, setDraft] = useState<Values | null>(null);
  const [saved, setSaved] = useState(false);
  const [problem, setProblem] = useState<ProblemErrors | null>(null);

  const save = useMutation({
    mutationFn: async (values: Values) => {
      const { data, error } = await fetchClient.PUT('/api/v1/settings/{namespace}', {
        params: { path: { namespace } },
        body: values,
      });
      throwIfProblem(error);
      return data;
    },
    onSuccess: async () => {
      setSaved(true);
      setProblem(null);
      await queryClient.invalidateQueries({ queryKey: ['get', '/api/v1/settings/{namespace}'] });
    },
    onError: (error: unknown) => {
      setSaved(false);
      // O erro chega como ProblemError: o corpo original (com `errors[]`) fica em `.problem`.
      setProblem(error instanceof ProblemError ? (error.problem as ProblemErrors) : null);
    },
  });

  if (query.isPending) return <p className="text-sm text-muted">{t('app.loading')}</p>;
  const values: Values = draft ?? resolvedValues(query.data).values;

  function update(key: string, value: unknown) {
    setDraft({ ...values, [key]: value });
    setSaved(false);
  }

  return (
    <form
      className="max-w-xl space-y-4"
      onSubmit={(event) => {
        event.preventDefault();
        save.mutate(values);
      }}
    >
      <h2 className="text-lg font-semibold">{title}</h2>
      {Object.entries(values).map(([key, value]) => {
        const id = `${namespace}-${key}`;
        if (typeof value === 'boolean') {
          return (
            <div key={key} className="flex items-center gap-2 text-sm">
              <input
                id={id}
                type="checkbox"
                checked={value}
                onChange={(event) => {
                  update(key, event.target.checked);
                }}
              />
              <label htmlFor={id}>{fieldLabel(key)}</label>
            </div>
          );
        }
        return (
          <div key={key} className="space-y-1 text-sm">
            <label htmlFor={id} className="block font-medium">
              {fieldLabel(key)}
            </label>
            <input
              id={id}
              type={typeof value === 'number' ? 'number' : 'text'}
              step={typeof value === 'number' ? 'any' : undefined}
              value={valueText(value)}
              onChange={(event) => {
                const raw = event.target.value;
                update(key, typeof value === 'number' ? Number(raw) : raw);
              }}
              className="w-full rounded-[var(--radius-control)] border border-border bg-bg px-2 py-1"
            />
          </div>
        );
      })}
      {problem?.errors?.map((item, index) => (
        <p key={index} role="alert" className="text-sm text-danger">
          {item.msg ?? item.message ?? problem.title}
        </p>
      ))}
      {problem && !problem.errors?.length && (
        <p role="alert" className="text-sm text-danger">
          {problem.title ?? t('settings.saveError')}
        </p>
      )}
      <div className="flex items-center gap-3">
        <button
          type="submit"
          disabled={save.isPending}
          className="rounded-[var(--radius-control)] bg-accent px-4 py-2 text-sm font-semibold text-white disabled:opacity-50"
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
