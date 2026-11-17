import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';

import { api, fetchClient } from '@/api/client';
import { InheritedField } from '@/components/InheritedField';
import type { SettingOrigin } from '@/components/InheritedField';
import { t } from '@/lib/i18n';
import { throwIfProblem } from '@/lib/problem';
import { valueText } from '@/lib/text';

import { resolvedValues } from './NamespaceForm';

type Values = Record<string, unknown>;

/**
 * Configurações do projeto com herança por campo (F0-T18b). O PUT envia só as sobrescritas:
 * o que não está sobrescrito continua herdado do global (a camada inteira é substituída).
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
  const [overrides, setOverrides] = useState<Values | null>(null);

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
    onSuccess: () =>
      queryClient.invalidateQueries({
        queryKey: ['get', '/api/v1/projects/{project_id}/settings/{namespace}'],
      }),
  });

  if (query.isPending) return <p className="text-sm text-muted">{t('app.loading')}</p>;
  const { values, origins } = resolvedValues(query.data);
  const current: Values = overrides ?? pickOverrides(values, origins);

  return (
    <form
      className="max-w-xl space-y-4"
      onSubmit={(event) => {
        event.preventDefault();
        save.mutate(current);
      }}
    >
      <h2 className="text-lg font-semibold">{title}</h2>
      {Object.keys(values).map((key) => {
        const overridden = key in current;
        const origin = (origins[key] ?? 'global') as SettingOrigin;
        const id = `${namespace}-${key}`;
        return (
          <InheritedField
            key={key}
            label={
              t(`settings.field.${key}`) === `settings.field.${key}`
                ? key
                : t(`settings.field.${key}`)
            }
            origin={origin}
            overridden={overridden}
            onOverride={() => {
              setOverrides({ ...current, [key]: values[key] });
            }}
            onRestore={() => {
              setOverrides(Object.fromEntries(Object.entries(current).filter(([k]) => k !== key)));
            }}
          >
            <input
              id={id}
              aria-label={key}
              value={valueText(overridden ? current[key] : values[key])}
              onChange={(event) => {
                setOverrides({ ...current, [key]: event.target.value });
              }}
              className="w-full rounded-[var(--radius-control)] border border-border bg-bg px-2 py-1"
            />
          </InheritedField>
        );
      })}
      <button
        type="submit"
        disabled={save.isPending}
        className="rounded-[var(--radius-control)] bg-accent px-4 py-2 text-sm font-semibold text-white disabled:opacity-50"
      >
        {t('settings.save')}
      </button>
    </form>
  );
}

/** Sobrescritas atuais: os campos cuja origem é o próprio projeto. */
function pickOverrides(values: Values, origins: Record<string, string>): Values {
  const result: Values = {};
  for (const key of Object.keys(values)) {
    if (origins[key] === 'project') result[key] = values[key];
  }
  return result;
}
