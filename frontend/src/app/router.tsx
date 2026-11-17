import { createBrowserRouter, createMemoryRouter, Navigate } from 'react-router-dom';
import type { RouteObject } from 'react-router-dom';

import { Layout } from '@/app/Layout';
import { PlaceholderPage } from '@/features/placeholders/PlaceholderPage';
import { OnboardingPage } from '@/features/onboarding/OnboardingPage';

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
      { path: '/settings/*', element: <PlaceholderPage /> },
    ],
  },
];

export function createAppRouter() {
  return createBrowserRouter(routes);
}

export function createTestRouter(initialEntries: string[]) {
  return createMemoryRouter(routes, { initialEntries });
}
