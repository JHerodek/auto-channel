import { useEffect } from 'react';
import { useLocation, useNavigate, useParams } from 'react-router-dom';

import { api } from '@/api/client';
import { readableTextOn } from '@/lib/color';
import { t } from '@/lib/i18n';

/** Seletor de projeto: o slug vem da URL (/p/:slug/…); trocar mantém a seção atual. */
export function ProjectSwitcher() {
  const navigate = useNavigate();
  const params = useParams();
  const location = useLocation();
  const projects = api.useQuery('get', '/api/v1/projects', { params: { query: { limit: 100 } } });
  const items = projects.data?.items ?? [];
  const current = items.find((project) => project.slug === params.slug);

  // A cor de destaque do projeto substitui o --accent padrão (UI-UX §1).
  useEffect(() => {
    const color = current?.accent_color;
    if (!color) return undefined;
    const root = document.documentElement.style;
    root.setProperty('--accent', color);
    // O texto dos botões acompanha o acento do projeto: escuro ou branco, o que contrastar mais.
    root.setProperty('--on-accent', readableTextOn(color));
    return () => {
      root.removeProperty('--accent');
      root.removeProperty('--on-accent');
    };
  }, [current?.accent_color]);

  return (
    <label className="flex items-center gap-2 text-sm text-muted">
      <span className="sr-only">{t('topbar.project')}</span>
      <select
        className="rounded-[var(--radius-control)] border border-border bg-surface px-2 py-1 text-text"
        value={params.slug ?? ''}
        onChange={(event) => {
          const slug = event.target.value;
          if (!slug) return;
          const section = location.pathname.split('/')[3] ?? 'dashboard';
          void navigate(`/p/${slug}/${section}`);
        }}
      >
        <option value="">{t('topbar.noProject')}</option>
        {items.map((project) => (
          <option key={project.id} value={project.slug}>
            {project.name}
          </option>
        ))}
      </select>
    </label>
  );
}
