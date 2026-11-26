// Navegação entre as telas de Configurações (docs/UI-UX.md §2): lista lateral e o conteúdo ao lado.
import { NavLink, Outlet } from 'react-router-dom';

import { t } from '@/lib/i18n';

const SECTIONS = [
  'providers',
  'models',
  'voices',
  'render',
  'video',
  'storage',
  'system',
  'appearance',
  'security',
  'backup',
  'about',
] as const;

export function SettingsLayout() {
  return (
    <div className="flex flex-col gap-6 md:flex-row">
      <nav aria-label={t('settings.nav.label')} className="md:w-48 md:shrink-0">
        <ul className="flex flex-wrap gap-1 md:flex-col">
          {SECTIONS.map((section) => (
            <li key={section}>
              <NavLink
                to={`/settings/${section}`}
                className={({ isActive }) =>
                  `block rounded-[var(--radius-control)] px-3 py-1.5 text-sm focus-visible:outline focus-visible:outline-2 ${
                    isActive
                      ? 'bg-surface-2 font-semibold text-accent-fg'
                      : 'text-muted hover:text-text'
                  }`
                }
              >
                {t(`settings.nav.${section}`)}
              </NavLink>
            </li>
          ))}
        </ul>
      </nav>
      <div className="min-w-0 flex-1">
        <Outlet />
      </div>
    </div>
  );
}
