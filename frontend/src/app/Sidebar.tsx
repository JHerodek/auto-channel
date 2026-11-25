import { NavLink, useParams } from 'react-router-dom';

import { t } from '@/lib/i18n';

const ITEMS = [
  { key: 'nav.pipeline', path: 'pipeline', icon: '▦' },
  { key: 'nav.ideas', path: 'ideas', icon: '✎' },
  { key: 'nav.calendar', path: 'calendar', icon: '▤' },
  { key: 'nav.engagement', path: 'engagement', icon: '✉' },
  { key: 'nav.analytics', path: 'analytics', icon: '↗' },
  { key: 'nav.revenue', path: 'revenue', icon: '$' },
  { key: 'nav.strategy', path: 'strategy', icon: '◎' },
  { key: 'nav.queue', path: '/queue', icon: '≡', global: true },
  { key: 'nav.settings', path: '/settings', icon: '⚙', global: true },
] as const;

/** Itens da barra inferior (celular): os cinco primeiros do menu original. */
const BOTTOM_KEYS: readonly string[] = [
  'nav.pipeline',
  'nav.ideas',
  'nav.calendar',
  'nav.engagement',
  'nav.queue',
];

function linkFor(item: (typeof ITEMS)[number], slug: string | undefined): string {
  if ('global' in item) return item.path;
  return slug ? `/p/${slug}/${item.path}` : '/projects';
}

/** Navegação lateral. ≥1280px: rótulos; 768–1279px: só ícones; <768px: barra inferior. */
export function Sidebar() {
  const { slug } = useParams();
  return (
    <>
      <nav
        aria-label={t('nav.label')}
        data-tour="sidebar"
        className="fixed inset-y-0 left-0 hidden w-16 flex-col gap-2 border-r border-border bg-surface p-3 md:flex xl:w-56"
      >
        {ITEMS.map((item) => (
          <NavLink
            key={item.key}
            to={linkFor(item, slug)}
            data-tour={`nav-${item.path.replace('/', '')}`}
            className={({ isActive }) =>
              `flex items-center gap-3 rounded-[var(--radius-control)] px-3 py-2 text-sm focus-visible:outline focus-visible:outline-2 ${
                isActive
                  ? 'bg-surface-2 font-semibold text-accent-fg'
                  : 'text-muted hover:text-text'
              }`
            }
          >
            <span aria-hidden="true">{item.icon}</span>
            <span className="sr-only xl:not-sr-only">{t(item.key)}</span>
            <span className="sr-only md:hidden">{t(item.key)}</span>
          </NavLink>
        ))}
      </nav>
      <nav
        aria-label={t('nav.bottom')}
        className="fixed inset-x-0 bottom-0 z-40 flex justify-around border-t border-border bg-surface p-2 md:hidden"
      >
        {ITEMS.filter((item) => BOTTOM_KEYS.includes(item.key)).map((item) => (
          <NavLink
            key={item.key}
            to={linkFor(item, slug)}
            className={({ isActive }) =>
              `flex flex-col items-center text-xs focus-visible:outline focus-visible:outline-2 ${
                isActive ? 'font-semibold text-accent-fg' : 'text-muted'
              }`
            }
          >
            <span aria-hidden="true">{item.icon}</span>
            <span>{t(item.key)}</span>
          </NavLink>
        ))}
      </nav>
    </>
  );
}
