import { useId } from 'react';
import type { ReactNode } from 'react';

import { t } from '@/lib/i18n';

export type SettingOrigin = 'system' | 'global' | 'project' | 'production';

interface InheritedFieldProps {
  label: string;
  origin: SettingOrigin;
  overridden: boolean;
  onOverride: () => void;
  onRestore: () => void;
  children: ReactNode;
}

const ORIGIN_KEY: Record<SettingOrigin, string> = {
  system: 'inherit.fromSystem',
  global: 'inherit.fromGlobal',
  project: 'inherit.fromProject',
  production: 'inherit.fromProduction',
};

/**
 * Herança explícita (UI-UX §1): selo "Herdado de…" ou "Sobrescrito" e o controle desabilitado
 * enquanto herdado. Os botões ficam fora do `fieldset` desabilitado e dizem de qual campo falam.
 */
export function InheritedField({
  label,
  origin,
  overridden,
  onOverride,
  onRestore,
  children,
}: InheritedFieldProps) {
  const labelId = useId();
  return (
    <div
      role="group"
      aria-labelledby={labelId}
      className="space-y-2 rounded-[var(--radius-control)] border border-border p-3"
    >
      <div id={labelId} className="text-sm font-medium">
        {label}
      </div>
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <span className="rounded-full bg-surface-2 px-2 py-0.5 text-muted">
          {overridden ? t('inherit.overridden') : t(ORIGIN_KEY[origin])}
        </span>
        <button
          type="button"
          aria-label={`${overridden ? t('inherit.restore') : t('inherit.override')} ${label}`}
          onClick={overridden ? onRestore : onOverride}
          className="rounded-[var(--radius-control)] border border-border px-2 py-1"
        >
          {overridden ? t('inherit.restore') : t('inherit.override')}
        </button>
      </div>
      <fieldset disabled={!overridden} className="contents">
        {children}
      </fieldset>
    </div>
  );
}
