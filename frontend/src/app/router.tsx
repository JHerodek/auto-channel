import { createBrowserRouter, createMemoryRouter, Navigate } from 'react-router-dom';
import type { RouteObject } from 'react-router-dom';

import { Layout } from '@/app/Layout';
import { PlaceholderPage } from '@/features/placeholders/PlaceholderPage';
import { OnboardingPage } from '@/features/onboarding/OnboardingPage';
import { ProvidersPage } from '@/features/settings/ProvidersPage';
import { ModelsPage, RenderPage, StoragePage, VoicesPage } from '@/features/settings/SettingsPages';
import { AppearancePage } from '@/features/settings/AppearancePage';
import {
  ProjectAiPage,
  ProjectGeneralPage,
  ProjectSchedulePage,
  ProjectVideoPage,
  ProjectVoicePage,
} from '@/features/settings/ProjectSettingsPages';

// Rotas do sitemap (UI-UX §2) como placeholders; cada tela entra na sua tarefa.
export const routes: RouteObject[] = [
  {
    element: <Layout />,
    children: [
      { path: '/', element: <Navigate to="/projects" replace /> },
      { path: '/onboarding', element: <OnboardingPage /> },
      { path: '/projects', element: <PlaceholderPage /> },
      { path: '/projects/new', element: <PlaceholderPage /> },
      { path: '/p/:slug/dashboard', element: <PlaceholderPage /> },
      { path: '/p/:slug/pipeline', element: <PlaceholderPage /> },
      { path: '/p/:slug/ideas', element: <PlaceholderPage /> },
      { path: '/p/:slug/calendar', element: <PlaceholderPage /> },
      { path: '/queue', element: <PlaceholderPage /> },
      { path: '/settings', element: <Navigate to="/settings/providers" replace /> },
      { path: '/settings/providers', element: <ProvidersPage /> },
      { path: '/settings/models', element: <ModelsPage /> },
      { path: '/settings/voices', element: <VoicesPage /> },
      { path: '/settings/render', element: <RenderPage /> },
      { path: '/settings/storage', element: <StoragePage /> },
      { path: '/settings/appearance', element: <AppearancePage /> },
      { path: '/p/:slug/settings/general', element: <ProjectGeneralPage /> },
      { path: '/p/:slug/settings/voice', element: <ProjectVoicePage /> },
      { path: '/p/:slug/settings/ai', element: <ProjectAiPage /> },
      { path: '/p/:slug/settings/video', element: <ProjectVideoPage /> },
      { path: '/p/:slug/settings/schedule', element: <ProjectSchedulePage /> },
    ],
  },
];

export function createAppRouter() {
  return createBrowserRouter(routes);
}

export function createTestRouter(initialEntries: string[]) {
  return createMemoryRouter(routes, { initialEntries });
}
