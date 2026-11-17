import { zodResolver } from '@hookform/resolvers/zod';
import { useEffect, useState } from 'react';
import { useForm } from 'react-hook-form';
import type { DefaultValues, FieldValues, Path, Resolver } from 'react-hook-form';
import type { ZodType } from 'zod';

import { api } from '@/api/client';
import { t } from '@/lib/i18n';

export interface FieldSpec<T extends FieldValues> {
  name: Path<T>;
  label: string;
  kind: 'text' | 'number' | 'select';
  options?: string[];
}

interface NamespaceFormProps<T extends FieldValues> {
  namespace: string;
  schema: ZodType<T>;
  defaults: T;
  fields: FieldSpec<T>[];
  title: string;
}

/** Formulário de um namespace global. Salva só os campos alterados, somados ao que já era do nível. */
export function NamespaceForm<T extends FieldValues>({
  namespace,
  schema,
  defaults,
  fields,
  title,
}: NamespaceFormProps<T>) {
  const layer = api.useQuery('get', '/api/v1/settings/{namespace}', {
    params: { path: { namespace } },
  });
  const resolved = api.useQuery('get', '/api/v1/settings/{namespace}', {
    params: { path: { namespace }, query: { resolved: true } },
  });
  const save = api.useMutation('put', '/api/v1/settings/{namespace}');
  const [status, setStatus] = useState('');

  const form = useForm<T>({
    resolver: zodResolver(schema as never) as unknown as Resolver<T>,
    defaultValues: defaults as DefaultValues<T>,
  });
  // O cliente tipado devolve união (nível próprio ou efetivo); lemos os dois campos com cast seguro.
  const effective = (resolved.data as { values?: Record<string, unknown> } | undefined)?.values;
  const ownValue = (layer.data as { value?: Record<string, unknown> } | undefined)?.value;

  // Valores efetivos (herdados ou do próprio nível) preenchem o formulário.
  useEffect(() => {
    if (effective) form.reset(effective as T);
  }, [effective, form]);

  async function onSubmit(values: T) {
    const dirty = form.formState.dirtyFields as Record<string, boolean | undefined>;
    const changed = Object.fromEntries(
      Object.entries(values).filter(([key]) => dirty[key]),
    ) as Partial<T>;
    const current = (ownValue ?? {}) as Partial<T>;
    try {
      await save.mutateAsync({
        params: { path: { namespace } },
        body: { ...current, ...changed },
      });
      setStatus(t('settings.saved'));
      form.reset(values);
    } catch (error) {
      const problem = error as { errors?: { field: string; message: string }[] };
      for (const item of problem.errors ?? []) {
        form.setError(item.field as Path<T>, { message: item.message });
      }
      setStatus('');
    }
  }

  return (
    <form
      onSubmit={(event) => {
        void form.handleSubmit(onSubmit)(event);
      }}
      className="max-w-xl space-y-4"
    >
      <h2 className="text-lg font-semibold">{title}</h2>
      {fields.map((field) => {
        const error = form.formState.errors[field.name]?.message;
        const id = `${namespace}-${field.name}`;
        return (
          <div key={id} className="space-y-1">
            <label htmlFor={id} className="block text-sm font-medium">
              {field.label}
            </label>
            {field.kind === 'select' ? (
              <select
                id={id}
                className="w-full rounded-[var(--radius-control)] border border-border bg-surface px-2 py-1"
                {...form.register(field.name)}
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
                className="w-full rounded-[var(--radius-control)] border border-border bg-surface px-2 py-1"
                {...form.register(field.name, { valueAsNumber: field.kind === 'number' })}
              />
            )}
            {error ? (
              <p role="alert" className="text-sm text-danger">
                {typeof error === 'string' ? error : t('settings.invalid')}
              </p>
            ) : null}
          </div>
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
