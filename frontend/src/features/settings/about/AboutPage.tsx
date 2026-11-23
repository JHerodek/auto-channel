import { useState } from 'react';
import { Link } from 'react-router-dom';

import { api } from '@/api/client';
import { t } from '@/lib/i18n';
import { problemMessage } from '@/lib/problem';

type DiagnosticStep = {
  step: string;
  status: 'ok' | 'fixed' | 'warn' | 'attention';
  message: string;
};
type RepairOutcome =
  { status: 'cancelled' } | { status: 'done'; exitCode: number; logPath: string | null };
type Bridge = {
  repair?: () => Promise<RepairOutcome>;
  openLogs?: () => Promise<void>;
  legalText?: (name: string) => Promise<string>;
};

const POLL_MS = 2000;
const MAX_DIAGNOSTIC_POLLS = 30;
const STATUS_ICON: Record<DiagnosticStep['status'], string> = {
  ok: '✓',
  fixed: '✓',
  warn: '!',
  attention: '✕',
};
const STATUS_TEXT: Record<DiagnosticStep['status'], string> = {
  ok: 'about.status.ok',
  fixed: 'about.status.fixed',
  warn: 'about.status.warn',
  attention: 'about.status.attention',
};
const DOCUMENT_CLASS =
  'max-h-64 overflow-auto whitespace-pre-wrap rounded-[var(--radius-control)] border border-border bg-surface p-3 text-xs';

function bridge(): Bridge | undefined {
  return (window as unknown as { autochannel?: Bridge }).autochannel;
}

function fill(template: string, values: Record<string, string>): string {
  return template.replace(/\{(\w+)\}/g, (_match, key: string) => values[key] ?? '');
}

// TODO(F2-T18): documentar o diagnóstico, o pacote e o reparo no manual (Configurações, Sobre).
/** Configurações, Sobre (F2-T12): versão, licença, avisos, diagnóstico e reparo. */
export default function AboutPage() {
  const version = api.useQuery('get', '/api/v1/system/version');
  const [notice, setNotice] = useState<string | null>(null);
  const [license, setLicense] = useState<string | null>(null);
  const [notices, setNotices] = useState<string | null>(null);
  const [diagnosticsOn, setDiagnosticsOn] = useState(false);
  const [repair, setRepair] = useState<RepairOutcome | null>(null);
  const [repairing, setRepairing] = useState(false);
  const desktop = bridge();

  const diagnostics = api.useQuery(
    'get',
    '/api/v1/system/diagnostics',
    {},
    {
      enabled: diagnosticsOn,
      retry: false,
      refetchInterval: (query) => {
        const data = query.state.data as { steps?: DiagnosticStep[] } | undefined;
        return data?.steps || query.state.dataUpdateCount >= MAX_DIAGNOSTIC_POLLS ? false : POLL_MS;
      },
    },
  );
  const runDiagnostics = api.useMutation('post', '/api/v1/system/diagnostics');
  const bundle = api.useMutation('post', '/api/v1/system/diagnostic-bundle');

  const steps = (diagnostics.data as { steps?: DiagnosticStep[] } | undefined)?.steps ?? [];
  const diagnosticsRunning = diagnosticsOn && steps.length === 0 && !diagnostics.isError;

  async function readDocument(name: string, show: (text: string) => void) {
    try {
      const text = desktop?.legalText ? await desktop.legalText(name) : '';
      if (!text) {
        setNotice(t('about.legal.error'));
        return;
      }
      show(text);
    } catch (failure) {
      setNotice(problemMessage(failure) ?? t('about.legal.error'));
    }
  }

  async function runRepair() {
    setRepairing(true);
    setNotice(null);
    try {
      setRepair((await desktop?.repair?.()) ?? { status: 'cancelled' });
    } catch (failure) {
      setNotice(problemMessage(failure) ?? t('about.repair.error'));
    } finally {
      setRepairing(false);
    }
  }

  const repairDone = repair?.status === 'done' ? repair : null;

  return (
    <main className="mx-auto max-w-2xl space-y-6 p-4">
      <h1 className="text-xl font-semibold">{t('about.title')}</h1>

      <section aria-labelledby="about-app" className="space-y-2 text-sm">
        <h2 id="about-app" className="text-lg font-semibold">
          Auto-Channel
        </h2>
        {version.isError ? (
          <p role="alert" className="text-danger-fg">
            {t('about.version.error')}
          </p>
        ) : (
          <p>
            {t('about.version')}: {version.data?.version ?? '…'}
          </p>
        )}
        <p>{t('about.author')}: jherodek</p>
        <p>{t('about.license')}</p>
        {desktop?.legalText ? (
          <>
            <button
              type="button"
              onClick={() => void readDocument('LICENSE', setLicense)}
              className="rounded-[var(--radius-control)] border border-border px-3 py-1"
            >
              {t('about.license.show')}
            </button>
            {license && (
              <pre tabIndex={0} aria-label={t('about.license.show')} className={DOCUMENT_CLASS}>
                {license}
              </pre>
            )}
            <button
              type="button"
              onClick={() => void readDocument('THIRD_PARTY_NOTICES.md', setNotices)}
              className="block rounded-[var(--radius-control)] border border-border px-3 py-1"
            >
              {t('about.notices.show')}
            </button>
            {notices && (
              <pre tabIndex={0} aria-label={t('about.notices.show')} className={DOCUMENT_CLASS}>
                {notices}
              </pre>
            )}
          </>
        ) : (
          <p className="text-muted">{t('about.legal.app_only')}</p>
        )}
      </section>

      <section aria-labelledby="about-diagnostics" className="space-y-3">
        <h2 id="about-diagnostics" className="text-lg font-semibold">
          {t('about.diagnostics.title')}
        </h2>
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            disabled={runDiagnostics.isPending || diagnosticsRunning}
            onClick={() => {
              setDiagnosticsOn(true);
              runDiagnostics.mutate({});
            }}
            className="rounded-[var(--radius-control)] border border-border px-3 py-2 text-sm"
          >
            {t('about.diagnostics.run')}
          </button>
          <button
            type="button"
            disabled={bundle.isPending}
            onClick={() => {
              bundle.mutate({});
            }}
            className="rounded-[var(--radius-control)] border border-border px-3 py-2 text-sm"
          >
            {t('about.bundle.create')}
          </button>
          {desktop?.repair ? (
            <button
              type="button"
              disabled={repairing}
              onClick={() => void runRepair()}
              className="rounded-[var(--radius-control)] bg-accent px-3 py-2 text-sm text-on-accent"
            >
              {t('about.repair.run')}
            </button>
          ) : (
            <p className="text-sm text-muted">{t('about.repair.app_only')}</p>
          )}
        </div>

        {/* Região de status sempre montada: leitores de tela anunciam o texto que muda nela. */}
        <div role="status" aria-live="polite" className="space-y-2 text-sm">
          {diagnosticsRunning && <p>{t('about.diagnostics.running')}</p>}
          {bundle.isSuccess && <p>{fill(t('about.bundle.done'), { name: bundle.data.name })}</p>}
          {repairDone?.exitCode === 0 && <p>{t('about.repair.ok')}</p>}
          {repairDone?.exitCode === 1 && <p>{t('about.repair.warnings')}</p>}
          {repair?.status === 'cancelled' && <p>{t('about.repair.cancelled')}</p>}
        </div>

        {steps.length > 0 && (
          <ul aria-label={t('about.diagnostics.list')} className="space-y-1 text-sm">
            {steps.map((item) => (
              <li key={item.step} className={item.status === 'attention' ? 'text-danger-fg' : ''}>
                <span aria-hidden="true">{STATUS_ICON[item.status]} </span>
                <span className="sr-only">{t(STATUS_TEXT[item.status])}: </span>
                <strong>{item.step}:</strong> {item.message}
              </li>
            ))}
          </ul>
        )}

        {repairDone && repairDone.exitCode !== 0 && repairDone.exitCode !== 1 && (
          <div role="alert" className="space-y-2 text-sm text-danger-fg">
            <p>{t('about.repair.attention')}</p>
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                onClick={() => void desktop?.openLogs?.()}
                className="rounded-[var(--radius-control)] border border-border px-3 py-1 text-sm text-text"
              >
                {t('about.repair.open_log')}
              </button>
              <Link to="/settings/backup" className="underline-offset-2 hover:underline">
                {t('about.repair.restore_backup')}
              </Link>
            </div>
          </div>
        )}

        {(diagnostics.isError || runDiagnostics.isError || bundle.isError) && (
          <p role="alert" className="text-sm text-danger-fg">
            {problemMessage(diagnostics.error) ??
              problemMessage(runDiagnostics.error) ??
              problemMessage(bundle.error) ??
              t('about.request.error')}
          </p>
        )}

        {notice && (
          <p role="alert" className="text-sm text-danger-fg">
            {notice}
          </p>
        )}
      </section>
    </main>
  );
}
