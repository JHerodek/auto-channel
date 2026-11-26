// Alertas da Visão Geral (ficha F4-T08): ícone, texto e a ação que resolve cada um.
import { Link } from 'react-router-dom';

import type { components } from '@/api/schema';
import { t } from '@/lib/i18n';

export type Alert = components['schemas']['AlertOut'];

interface AlertAction {
  label: string;
  to: string;
}

interface AlertView {
  icon: string;
  tone: 'warning' | 'danger';
  text: string;
  action: AlertAction | null;
}

const PLATFORM_LABEL: Record<string, string> = { youtube: 'YouTube' };

/** Acrescenta a porcentagem ao texto; sem valor (nulo), não escreve "0%" no lugar. */
function withPct(text: string, pct: number | null | undefined): string {
  return pct === null || pct === undefined ? text : `${text} ${String(pct)}%`;
}

const TONE_CLASS = { warning: 'text-warning-fg', danger: 'text-danger-fg' } as const;

/** Texto, ícone e ação de cada tipo de alerta. Os campos vêm do `AlertOut` da API. */
export function describeAlert(alert: Alert): AlertView {
  const slug = alert.project_slug;
  const prefix = alert.project_name ? `${alert.project_name}: ` : '';
  switch (alert.kind) {
    case 'budget_alert':
      return {
        icon: '!',
        tone: 'warning',
        text: withPct(`${prefix}${t('overview.alert.budget')}`, alert.pct),
        action: slug
          ? { label: t('overview.alert.adjustBudget'), to: `/p/${slug}/settings/ai` }
          : null,
      };
    case 'quota_exhausted':
      return {
        icon: '⛔',
        tone: 'danger',
        text: t('overview.alert.quota'),
        action: { label: t('overview.alert.viewQueue'), to: '/queue' },
      };
    case 'disk_alert':
      return {
        icon: '!',
        tone: 'warning',
        text: withPct(t('overview.alert.disk'), alert.pct),
        action: { label: t('overview.alert.freeSpace'), to: '/settings/storage' },
      };
    case 'token_revoked': {
      const platform = PLATFORM_LABEL[alert.platform ?? ''] ?? alert.platform ?? '';
      return {
        icon: '⛔',
        tone: 'danger',
        text: `${prefix}${t('overview.alert.revoked')} ${platform}`,
        action: slug
          ? {
              label: `${t('overview.alert.reconnect')} ${platform}`,
              to: `/p/${slug}/settings/accounts`,
            }
          : null,
      };
    }
    case 'job_dead':
      return {
        icon: '⛔',
        tone: 'danger',
        text: `${prefix}${String(alert.count ?? 0)} ${t('overview.alert.dead')}`,
        action: { label: t('overview.alert.viewQueue'), to: '/queue' },
      };
  }
}

export function AlertsPanel({ alerts }: { alerts: Alert[] }) {
  if (alerts.length === 0) {
    return <p className="text-sm text-muted">{t('overview.alert.none')}</p>;
  }
  return (
    <ul className="flex flex-col gap-2">
      {alerts.map((alert, index) => {
        const view = describeAlert(alert);
        return (
          <li
            key={`${alert.kind}-${alert.project_id ?? 'global'}-${String(index)}`}
            className="flex flex-wrap items-center justify-between gap-2 rounded-[var(--radius-control)] border border-border bg-surface p-3 text-sm text-text"
          >
            <span className="flex items-center gap-2">
              <span aria-hidden="true" className={`font-semibold ${TONE_CLASS[view.tone]}`}>
                {view.icon}
              </span>
              <span>{view.text}</span>
            </span>
            {view.action ? (
              <Link to={view.action.to} className="font-medium text-accent-fg underline">
                {view.action.label}
              </Link>
            ) : null}
          </li>
        );
      })}
    </ul>
  );
}
