import { createBrowserRouter, createMemoryRouter, Navigate, Outlet } from 'react-router-dom';
import type { RouteObject } from 'react-router-dom';

import { DevTokenPage } from '@/app/DevTokenGate';
import { Layout } from '@/app/Layout';
import { AuthGuard } from '@/features/auth/AuthGuard';
import LoginPage from '@/features/auth/LoginPage';
import SetupPage from '@/features/auth/SetupPage';
import SecurityPage from '@/features/auth/SecurityPage';
import { OnboardingGate } from '@/features/onboarding/OnboardingGate';
import OnboardingPage from '@/features/onboarding/OnboardingPage';
import AnalyticsPage from '@/features/analytics/AnalyticsPage';
import RevenuePage from '@/features/revenue/RevenuePage';
import HooksTab from '@/features/strategy/HooksTab';
import MonetizationTab from '@/features/strategy/MonetizationTab';
import KeywordsTab from '@/features/strategy/KeywordsTab';
import PostingTimesRoute from '@/features/strategy/PostingTimesRoute';
import StrategyLayout from '@/features/strategy/StrategyLayout';
import HelpPage from '@/features/help/HelpPage';
import IdeasPage from '@/features/ideas/IdeasPage';
import OverviewPage from '@/features/overview/OverviewPage';
import CalendarPage from '@/features/calendar/CalendarPage';
import PublicationsPage from '@/features/distribution/PublicationsPage';
import SeriesPage from '@/features/series/SeriesPage';
import EngagementPage from '@/features/engagement/EngagementPage';
import PipelinePage from '@/features/pipeline/PipelinePage';
import PipelineRedirect from '@/features/pipeline/PipelineRedirect';
import StudioPage from '@/features/production/studio/StudioPage';
import QueuePage from '@/features/queue/QueuePage';
import ProjectSettingsPage from '@/features/projects/ProjectSettingsPage';
import { PlaceholderPage } from '@/features/placeholders/PlaceholderPage';
import AppearancePage from '@/features/settings/AppearancePage';
import AboutPage from '@/features/settings/about/AboutPage';
import SystemPage from '@/features/settings/system/SystemPage';
import { BackupPage } from '@/features/settings/backup/BackupPage';
import { SettingsLayout } from '@/features/settings/SettingsLayout';
import { VideoGenSettingsPage } from '@/features/settings/video-gen/VideoGenSettingsPage';
import ProvidersPage from '@/features/settings/ProvidersPage';
import {
  AiSettingsPage,
  RenderSettingsPage,
  StorageSettingsPage,
  VoiceSettingsPage,
} from '@/features/settings/GlobalSettingsPages';

const PROJECT_SECTIONS = [
  'general',
  'voice',
  'ai',
  'video',
  'schedule',
  'accounts',
  'revenue',
] as const;

// Rotas do sitemap (UI-UX §2). Telas ainda não construídas seguem como placeholder.
export const routes: RouteObject[] = [
  { path: '/login', element: <LoginPage /> },
  { path: '/setup', element: <SetupPage /> },
  { path: '/dev-token', element: <DevTokenPage /> },
  {
    // Portão: login (quando ligado) e onboarding (quando pendente).
    element: (
      <AuthGuard>
        <Outlet />
      </AuthGuard>
    ),
    children: [
      {
        path: '/onboarding',
        element: (
          <OnboardingGate>
            <OnboardingPage />
          </OnboardingGate>
        ),
      },
      {
        element: (
          <OnboardingGate>
            <Layout />
          </OnboardingGate>
        ),
        children: [
          { path: '/', element: <OverviewPage /> },
          { path: '/projects', element: <PlaceholderPage /> },
          { path: '/projects/new', element: <PlaceholderPage /> },
          { path: '/p/:slug/dashboard', element: <PlaceholderPage /> },
          { path: '/p/:slug', element: <PipelineRedirect /> },
          { path: '/p/:slug/pipeline', element: <PipelinePage /> },
          { path: '/p/:slug/production/:productionId', element: <StudioPage /> },
          { path: '/p/:slug/ideas', element: <IdeasPage /> },
          { path: '/p/:slug/analytics', element: <AnalyticsPage /> },
          { path: '/p/:slug/revenue', element: <RevenuePage /> },
          {
            path: '/p/:slug/strategy',
            element: <StrategyLayout />,
            children: [
              { index: true, element: <KeywordsTab /> },
              { path: 'posting-times', element: <PostingTimesRoute /> },
              { path: 'hooks', element: <HooksTab /> },
              { path: 'monetization', element: <MonetizationTab /> },
            ],
          },
          { path: '/p/:slug/calendar', element: <CalendarPage /> },
          { path: '/p/:slug/series', element: <SeriesPage /> },
          { path: '/p/:slug/engagement', element: <EngagementPage /> },
          { path: '/p/:slug/distribution', element: <PublicationsPage /> },
          ...PROJECT_SECTIONS.map((section) => ({
            path: `/p/:slug/settings/${section}`,
            element: <ProjectSettingsPage section={section} />,
          })),
          { path: '/queue', element: <QueuePage /> },
          { path: '/help', element: <HelpPage /> },
          { path: '/help/:capitulo', element: <HelpPage /> },
          { path: '/settings', element: <Navigate to="/settings/providers" replace /> },
          {
            element: <SettingsLayout />,
            children: [
              { path: '/settings/providers', element: <ProvidersPage /> },
              { path: '/settings/models', element: <AiSettingsPage /> },
              { path: '/settings/voices', element: <VoiceSettingsPage /> },
              { path: '/settings/render', element: <RenderSettingsPage /> },
              { path: '/settings/video', element: <VideoGenSettingsPage /> },
              { path: '/settings/storage', element: <StorageSettingsPage /> },
              { path: '/settings/backup', element: <BackupPage /> },
              { path: '/settings/about', element: <AboutPage /> },
              { path: '/settings/system', element: <SystemPage /> },
              { path: '/settings/appearance', element: <AppearancePage /> },
              { path: '/settings/security', element: <SecurityPage /> },
            ],
          },
        ],
      },
    ],
  },
];

export function createAppRouter() {
  return createBrowserRouter(routes);
}

export function createTestRouter(initialEntries: string[]) {
  return createMemoryRouter(routes, { initialEntries });
}
