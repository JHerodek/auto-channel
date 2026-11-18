// Visão Geral (UI-UX §4.1, rota "/"): cartão "Primeiro vídeo" e os canais do usuário.
import { Link } from 'react-router-dom';

import { api } from '@/api/client';
import { t } from '@/lib/i18n';

import { FirstVideoChecklist } from './FirstVideoChecklist';

export default function OverviewPage() {
  const projects = api.useQuery('get', '/api/v1/projects', { params: { query: { limit: 100 } } });
  const items = projects.data?.items ?? [];
  const first = items[0];

  return (
    <div className="flex flex-col gap-8">
      <h1 className="text-2xl font-semibold text-text">{t('overview.title')}</h1>
      <FirstVideoChecklist slug={first?.slug} />
      <section aria-labelledby="channels-title" className="flex flex-col gap-2">
        <h2 id="channels-title" className="text-lg font-medium text-text">
          {t('overview.channels')}
        </h2>
        {items.length === 0 ? (
          <p className="text-sm text-muted">{t('overview.noChannels')}</p>
        ) : (
          <ul className="flex flex-col gap-1">
            {items.map((project) => (
              <li key={project.id}>
                <Link to={`/p/${project.slug}/pipeline`} className="text-accent-fg underline">
                  {project.name}
                </Link>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
