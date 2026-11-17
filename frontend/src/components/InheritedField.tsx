import type { ReactNode } from 'react';

import { t } from '@/lib/i18n';

export type ValueOrigin = 'system' | 'global' | 'project' | 'production';

export interface InheritedFieldProps {
  /** id do controle filho: o rótulo fica associado a ele. */
  id: string;
  label: string;
  origin: ValueOrigin;
  overridden: boolean;
  onOverride: () => void;
  onRestore: () => void;
  children: ReactNode;
}

/** Campo com herança explícita: herdado fica desabilitado; sobrescrito pode ser editado. */
export function InheritedField({
  id,
  label,
  origin,
  overridden,
  onOverride,
  onRestore,
  children,
}: InheritedFieldProps) {
  return (
    <div className="space-y-1">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <label htmlFor={id} className="text-sm font-medium">
          {label}
        </label>
        {overridden ? (
          <button
            type="button"
            onClick={onRestore}
            className="rounded-[var(--radius-control)] border border-border px-2 py-0.5 text-sm"
          >
            {t('settings.inherit.restore')}
          </button>
        ) : (
          <span className="flex items-center gap-2 text-sm text-muted">
            {t(`settings.inherit.from.${origin}`)}
            <button
              type="button"
              onClick={onOverride}
              className="rounded-[var(--radius-control)] border border-border px-2 py-0.5"
            >
              {t('settings.inherit.override')}
            </button>
          </span>
        )}
      </div>
      <fieldset disabled={!overridden} className="min-w-0">
        {children}
      </fieldset>
    </div>
  );
}
