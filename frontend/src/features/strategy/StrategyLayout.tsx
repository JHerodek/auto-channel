// Moldura da Estratégia (UI-UX §4.8): título da página e abas por rota. Cada aba é um link, com
// `aria-current` na ativa, para funcionar com teclado e leitor de tela.
import { NavLink, Outlet, useParams } from 'react-router-dom';

import { t } from '@/lib/i18n';

const TABS = [
  { to: '', key: 'strategy.nav.keywords', end: true },
  { to: 'posting-times', key: 'strategy.nav.posting', end: false },
  { to: 'hooks', key: 'strategy.nav.hooks', end: false },
  { to: 'monetization', key: 'strategy.nav.monetization', end: false },
] as const;

export default function StrategyLayout() {
  const { slug = '' } = useParams();
  const base = `/p/${slug}/strategy`;
  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-2xl font-semibold text-text">{t('strategy.page.title')}</h1>
      <nav aria-label={t('strategy.nav.label')} className="flex flex-wrap gap-2">
        {TABS.map((tab) => (
          <NavLink
            key={tab.key}
            to={tab.to === '' ? base : `${base}/${tab.to}`}
            end={tab.end}
            className={({ isActive }) =>
              `rounded-[var(--radius-control)] border px-3 py-1 text-sm ${
                isActive
                  ? 'border-accent bg-accent text-accent-fg'
                  : 'border-border bg-surface text-text'
              }`
            }
          >
            {t(tab.key)}
          </NavLink>
        ))}
      </nav>
      <Outlet />
    </div>
  );
}
