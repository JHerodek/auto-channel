import { useEffect, useState } from 'react';

import { api } from '@/api/client';
import { t } from '@/lib/i18n';
import { problemMessage } from '@/lib/problem';

import { AgentModeSection } from './AgentModeSection';

type ComponentsState = { shortcut: boolean; autoStart: boolean };
type Bridge = {
  createShortcut?: () => Promise<string>;
  componentsState?: () => Promise<ComponentsState>;
  setAutoStart?: (enabled: boolean) => Promise<void>;
};
type VoiceItem = {
  id: string;
  language: string;
  size_mb: number;
  license_name: string;
  license_url: string;
  installed: boolean;
};

const POLL_MS = 3000;
const MAX_POLLS = 40; // ~2 min: depois disso a tela para de consultar e mostra o estado atual

function bridge(): Bridge | undefined {
  return (window as unknown as { autochannel?: Bridge }).autochannel;
}

// TODO(F2-T18): documentar atalho, início com o Windows e vozes Piper no manual (Configurações, Sistema).
/** Configurações, Sistema (F2-T15): atalho, início com o Windows e vozes Piper sob demanda. */
export default function SystemPage() {
  const desktop = bridge();
  const [components, setComponents] = useState<ComponentsState | null>(null);
  const [status, setStatus] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [downloadingId, setDownloadingId] = useState<string | null>(null);
  const catalog = api.useQuery(
    'get',
    '/api/v1/voices/catalog',
    {},
    {
      retry: false,
      refetchInterval: (query) => {
        const items = (query.state.data as { items?: VoiceItem[] } | undefined)?.items ?? [];
        const stillDownloading = items.some((v) => v.id === downloadingId && !v.installed);
        return stillDownloading && query.state.dataUpdateCount < MAX_POLLS ? POLL_MS : false;
      },
    },
  );
  const install = api.useMutation('post', '/api/v1/voices/{voice_id}/actions/install');
  const remove = api.useMutation('delete', '/api/v1/voices/{voice_id}');

  useEffect(() => {
    let active = true;
    desktop?.componentsState?.().then(
      (state) => {
        if (active) setComponents(state);
      },
      () => {
        if (active) setError(t('system.components.error'));
      },
    );
    return () => {
      active = false;
    };
  }, [desktop]);

  async function createShortcut() {
    setStatus(null);
    setError(null);
    try {
      await desktop?.createShortcut?.();
      setStatus(t('system.shortcut.created'));
      setComponents((current) => (current ? { ...current, shortcut: true } : current));
    } catch (failure) {
      setError(problemMessage(failure) ?? t('system.shortcut.error'));
    }
  }

  async function toggleAutoStart(enabled: boolean) {
    setStatus(null);
    setError(null);
    try {
      await desktop?.setAutoStart?.(enabled);
      setComponents((current) => (current ? { ...current, autoStart: enabled } : current));
      setStatus(enabled ? t('system.autostart.on') : t('system.autostart.off'));
    } catch (failure) {
      setError(problemMessage(failure) ?? t('system.autostart.error'));
    }
  }

  function download(voiceId: string) {
    setStatus(null);
    setError(null);
    install.mutate(
      { params: { path: { voice_id: voiceId } }, body: { accepted_license: true } },
      {
        onSuccess: () => {
          setDownloadingId(voiceId);
          setStatus(t('system.voices.started'));
        },
        onError: (failure) => {
          setError(problemMessage(failure) ?? t('system.voices.install_error'));
        },
      },
    );
  }

  function removeVoice(voiceId: string) {
    setStatus(null);
    setError(null);
    remove.mutate(
      { params: { path: { voice_id: voiceId } } },
      {
        onSuccess: () => {
          setStatus(t('system.voices.removed'));
          void catalog.refetch();
        },
        onError: (failure) => {
          setError(problemMessage(failure) ?? t('system.voices.remove_error'));
        },
      },
    );
  }

  const items = catalog.data?.items ?? [];

  return (
    <main className="mx-auto max-w-2xl space-y-6 p-4">
      <h1 className="text-xl font-semibold">{t('system.title')}</h1>

      <AgentModeSection />

      <section aria-labelledby="system-components" className="space-y-3">
        <h2 id="system-components" className="text-lg font-semibold">
          {t('system.components.title')}
        </h2>
        {desktop?.createShortcut ? (
          <div className="flex flex-wrap items-center gap-3 text-sm">
            <button
              type="button"
              onClick={() => void createShortcut()}
              className="rounded-[var(--radius-control)] border border-border px-3 py-2"
            >
              {t('system.shortcut.create')}
            </button>
            {components?.shortcut && <span>{t('system.shortcut.exists')}</span>}
          </div>
        ) : (
          <p className="text-sm text-muted">{t('system.app_only')}</p>
        )}
        {desktop?.setAutoStart && components && (
          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={components.autoStart}
              onChange={(event) => {
                void toggleAutoStart(event.target.checked);
              }}
            />
            {t('system.autostart.label')}
          </label>
        )}
      </section>

      <section aria-labelledby="system-voices" className="space-y-3">
        <h2 id="system-voices" className="text-lg font-semibold">
          {t('system.voices.title')}
        </h2>
        {catalog.isPending && <p className="text-sm text-muted">{t('system.voices.loading')}</p>}
        {catalog.isError && (
          <div role="alert" className="flex flex-wrap items-center gap-3 text-sm text-danger-fg">
            <p>{t('system.voices.catalog_error')}</p>
            <button
              type="button"
              onClick={() => void catalog.refetch()}
              className="rounded-[var(--radius-control)] border border-border px-3 py-1 text-text"
            >
              {t('system.voices.retry')}
            </button>
          </div>
        )}
        {catalog.isSuccess && items.length === 0 && (
          <p className="text-sm text-muted">{t('system.voices.empty')}</p>
        )}
        <ul className="space-y-4">
          {items.map((voice) => {
            const downloading = downloadingId === voice.id && !voice.installed;
            return (
              <li
                key={voice.id}
                className="space-y-2 rounded-[var(--radius-card)] border border-border bg-surface p-3 text-sm"
              >
                <p>
                  <strong>{voice.id}</strong> · {voice.language} · {String(voice.size_mb)} MB
                </p>
                <p>
                  {t('system.voices.license')}:{' '}
                  <a
                    href={voice.license_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="underline"
                  >
                    {voice.license_name}
                    <span className="sr-only"> ({t('system.voices.new_tab')})</span>
                  </a>
                </p>
                {voice.installed ? (
                  <button
                    type="button"
                    aria-label={`${t('system.voices.remove')} ${voice.id}`}
                    disabled={remove.isPending}
                    onClick={() => {
                      removeVoice(voice.id);
                    }}
                    className="rounded-[var(--radius-control)] border border-border px-3 py-1"
                  >
                    {t('system.voices.remove')}
                  </button>
                ) : downloading ? (
                  <p role="status" className="text-muted">
                    {t('system.voices.downloading')}
                  </p>
                ) : (
                  <VoiceAccept
                    voice={voice}
                    busy={install.isPending}
                    onInstall={() => {
                      download(voice.id);
                    }}
                  />
                )}
              </li>
            );
          })}
        </ul>
      </section>

      <div role="status" aria-live="polite" className="text-sm">
        {status}
      </div>
      {error && (
        <p role="alert" className="text-sm text-danger-fg">
          {error}
        </p>
      )}
    </main>
  );
}

function VoiceAccept({
  voice,
  busy,
  onInstall,
}: {
  voice: VoiceItem;
  busy: boolean;
  onInstall: () => void;
}) {
  const [accepted, setAccepted] = useState(false);
  const checkboxId = `accept-${voice.id}`;
  return (
    <div className="flex flex-wrap items-center gap-3">
      <label htmlFor={checkboxId} className="flex items-center gap-2">
        <input
          id={checkboxId}
          type="checkbox"
          checked={accepted}
          onChange={(event) => {
            setAccepted(event.target.checked);
          }}
        />
        {t('system.voices.accept').replace('{license}', voice.license_name)}
      </label>
      <button
        type="button"
        aria-label={`${t('system.voices.download')} ${voice.id}`}
        disabled={!accepted || busy}
        onClick={onInstall}
        className="rounded-[var(--radius-control)] bg-accent px-3 py-1 text-on-accent disabled:opacity-60"
      >
        {t('system.voices.download')}
      </button>
    </div>
  );
}
