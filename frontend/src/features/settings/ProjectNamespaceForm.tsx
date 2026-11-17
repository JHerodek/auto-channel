import { useState } from 'react';

import { api } from '@/api/client';
import { InheritedField } from '@/components/InheritedField';
import type { ValueOrigin } from '@/components/InheritedField';
import { t } from '@/lib/i18n';

export interface ProjectFieldSpec {
  name: string;
  label: string;
  kind: 'text' | 'number' | 'select';
  options?: string[];
}

interface ProjectNamespaceFormProps {
  projectId: string;
  namespace: string;
  title: string;
  fields: ProjectFieldSpec[];
}

type Values = Record<string, unknown>;

/** Configurações do projeto: campo herdado fica travado; "Sobrescrever" copia o valor atual. */
export function ProjectNamespaceForm({
  projectId,
  namespace,
  title,
  fields,
}: ProjectNamespaceFormProps) {
  const path = { project_id: projectId, namespace };
  const resolved = api.useQuery('get', '/api/v1/projects/{project_id}/settings/{namespace}', {
    params: { path, query: { resolved: true } },
  });
  const own = api.useQuery('get', '/api/v1/projects/{project_id}/settings/{namespace}', {
    params: { path },
  });
  const save = api.useMutation('put', '/api/v1/projects/{project_id}/settings/{namespace}');
  const [overrides, setOverrides] = useState<Values | null>(null);
  const [status, setStatus] = useState('');

  const effective = resolved.data as
    { values?: Values; origins?: Record<string, string> } | undefined;
  const origins: Record<string, string> = effective?.origins ?? {};
  const values: Values = effective?.values ?? {};
  // Começa com o que já é sobrescrito neste projeto (origem "project" na resolução).
  const current: Values =
    overrides ??
    Object.fromEntries(
      Object.entries(origins)
        .filter(([, origin]) => origin === 'project')
        .map(([key]) => [key, values[key]]),
    );

  function set(next: Values) {
    setOverrides(next);
    setStatus('');
  }

  async function onSave() {
    await save.mutateAsync({ params: { path }, body: current });
    setStatus(t('settings.saved'));
    setOverrides(null);
    await own.refetch();
    await resolved.refetch();
  }

  return (
    <form
      className="max-w-xl space-y-4"
      onSubmit={(event) => {
        event.preventDefault();
        void onSave();
      }}
    >
      <h2 className="text-lg font-semibold">{title}</h2>
      {fields.map((field) => {
        const overridden = field.name in current;
        const origin = (origins[field.name] ?? 'system') as ValueOrigin;
        const raw = overridden ? current[field.name] : values[field.name];
        const value = typeof raw === 'string' || typeof raw === 'number' ? raw : '';
        const id = `${namespace}-${field.name}`;
        const onChange = (raw: string) => {
          const parsed = field.kind === 'number' ? Number(raw) : raw;
          set({ ...current, [field.name]: parsed });
        };
        return (
          <InheritedField
            key={id}
            id={id}
            label={field.label}
            origin={origin}
            overridden={overridden}
            onOverride={() => {
              set({ ...current, [field.name]: values[field.name] });
            }}
            onRestore={() => {
              set(
                Object.fromEntries(Object.entries(current).filter(([key]) => key !== field.name)),
              );
            }}
          >
            {field.kind === 'select' ? (
              <select
                id={id}
                value={String(value)}
                onChange={(event) => {
                  onChange(event.target.value);
                }}
                className="w-full rounded-[var(--radius-control)] border border-border bg-surface px-2 py-1"
              >
                {field.options?.map((option) => (
                  <option key={option} value={option}>
                    {option}
                  </option>
                ))}
              </select>
            ) : (
              <input
                id={id}
                type={field.kind === 'number' ? 'number' : 'text'}
                step="any"
                value={String(value)}
                onChange={(event) => {
                  onChange(event.target.value);
                }}
                className="w-full rounded-[var(--radius-control)] border border-border bg-surface px-2 py-1"
              />
            )}
          </InheritedField>
        );
      })}
      <button
        type="submit"
        disabled={save.isPending}
        className="rounded-[var(--radius-control)] bg-accent px-4 py-2 text-bg disabled:opacity-60"
      >
        {t('onboarding.save')}
      </button>
      <p aria-live="polite" className="text-sm text-muted">
        {status}
      </p>
    </form>
  );
}
