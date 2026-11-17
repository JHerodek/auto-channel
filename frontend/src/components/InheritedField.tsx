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

/** Herança explícita (UI-UX §1): o controle fica desabilitado enquanto o valor é herdado. */
export function InheritedField({
  label,
  origin,
  overridden,
  onOverride,
  onRestore,
  children,
}: InheritedFieldProps) {
  return (
    <fieldset className="space-y-2 rounded-[var(--radius-control)] border border-border p-3">
      <legend className="px-1 text-sm font-medium">{label}</legend>
      <div className="flex flex-wrap items-center gap-2 text-xs">
        {overridden ? (
          <button
            type="button"
            onClick={onRestore}
            className="rounded-[var(--radius-control)] border border-border px-2 py-1"
          >
            {t('inherit.restore')}
          </button>
        ) : (
          <>
            <span className="rounded-full bg-surface-2 px-2 py-0.5 text-muted">
              {t(ORIGIN_KEY[origin])}
            </span>
            <button
              type="button"
              onClick={onOverride}
              className="rounded-[var(--radius-control)] border border-border px-2 py-1"
            >
              {t('inherit.override')}
            </button>
          </>
        )}
      </div>
      <div
        className={overridden ? '' : 'pointer-events-none opacity-60'}
        aria-disabled={!overridden}
      >
        <fieldset disabled={!overridden} className="contents">
          {children}
        </fieldset>
      </div>
    </fieldset>
  );
}
