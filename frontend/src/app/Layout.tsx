import { Outlet, useMatch, useNavigate } from 'react-router-dom';

import { DevTokenGate } from '@/app/DevTokenGate';
import { Sidebar } from '@/app/Sidebar';
import { ReconnectBanner } from '@/app/ReconnectBanner';
import { Topbar } from '@/app/Topbar';
import { t } from '@/lib/i18n';
import { HelpPanel } from '@/features/help/HelpPanel';
import { TourController } from '@/features/help/tour/TourController';
import { useChord } from '@/features/pipeline/shortcuts';

export function Layout() {
  const projectMatch = useMatch('/p/:slug/*');
  const navigate = useNavigate();
  // G e depois P: abre a Esteira do projeto atual, de qualquer tela dele.
  useChord('g', 'p', () => {
    if (projectMatch) void navigate(`/p/${projectMatch.params.slug ?? ''}/pipeline`);
  });

  return (
    <div className="min-h-screen bg-bg text-text">
      <a
        href="#conteudo"
        className="sr-only focus:not-sr-only focus:fixed focus:left-2 focus:top-2 focus:z-50 focus:rounded-[var(--radius-control)] focus:bg-surface focus:px-3 focus:py-2 focus:text-text"
      >
        {t('app.skipToContent')}
      </a>
      <TourController />
      <Sidebar />
      <div className="pb-20 md:pb-6 md:pl-16 xl:pl-56">
        <Topbar />
        <ReconnectBanner />
        <main id="conteudo" tabIndex={-1} className="p-4 outline-none md:p-6">
          <Outlet />
        </main>
      </div>
      <HelpPanel />
      <DevTokenGate />
    </div>
  );
}
