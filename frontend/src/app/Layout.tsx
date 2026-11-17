import { Outlet } from 'react-router-dom';

import { DevTokenGate } from '@/app/DevTokenGate';
import { Sidebar } from '@/app/Sidebar';
import { Topbar } from '@/app/Topbar';
import { HelpPanel } from '@/features/help/HelpPanel';

export function Layout() {
  return (
    <div className="min-h-screen bg-bg text-text">
      <Sidebar />
      <div className="pb-20 md:pb-6 md:pl-16 xl:pl-56">
        <Topbar />
        <main id="conteudo" className="p-4 md:p-6">
          <Outlet />
        </main>
      </div>
      <HelpPanel />
      <DevTokenGate />
    </div>
  );
}
