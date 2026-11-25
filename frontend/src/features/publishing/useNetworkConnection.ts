// Conexão de uma rede (TikTok, Instagram ou Facebook) a um projeto: início do OAuth, acompanhamento
// do estado da conta, tempo limite e desconexão. O YouTube tem o hook próprio (useYoutubeConnection).
import { useQueryClient } from '@tanstack/react-query';
import { useEffect, useState } from 'react';

import { api } from '@/api/client';
import type { components } from '@/api/schema';

type Account = components['schemas']['AccountOut'];
type Platforms = components['schemas']['PlatformsOut'];
type Interval = number | false | ((data: Platforms | undefined) => number | false);

export type AccountState = Account['status'];
export type ConnectablePlatform = Extract<Account['platform'], 'tiktok' | 'instagram' | 'facebook'>;
export type InstagramLoginType = 'business_login_for_instagram' | 'facebook_login_for_business';

/** Redes que se conectam por esta tela (o X ainda não tem conexão). */
export const CONNECTABLE_PLATFORMS: readonly ConnectablePlatform[] = [
  'tiktok',
  'instagram',
  'facebook',
];
export const INSTAGRAM_LOGIN_TYPES: readonly InstagramLoginType[] = [
  'business_login_for_instagram',
  'facebook_login_for_business',
];

export const PLATFORMS_PATH = '/api/v1/projects/{project_id}/platforms';
const START_PATH = '/api/v1/projects/{project_id}/oauth/{platform}/start';
const DISCONNECT_PATH = '/api/v1/projects/{project_id}/oauth/{platform}/actions/disconnect';

export const NETWORK_POLL_MS = 2000;
export const NETWORK_CONNECT_TIMEOUT_MS = 5 * 60_000;

/** Hosts de consentimento esperados por rede (sempre https). */
const AUTHORIZE_HOSTS: Record<ConnectablePlatform, readonly string[]> = {
  tiktok: ['www.tiktok.com'],
  instagram: ['www.instagram.com', 'www.facebook.com'],
  facebook: ['www.facebook.com'],
};

/** Só o endereço de consentimento da própria rede (https) é aberto; qualquer outro é recusado. */
export function isAuthorizeUrlFor(platform: ConnectablePlatform, value: unknown): value is string {
  if (typeof value !== 'string') return false;
  try {
    const url = new URL(value);
    return url.protocol === 'https:' && AUTHORIZE_HOSTS[platform].includes(url.hostname);
  } catch {
    return false;
  }
}

/** Do mais ao menos "vivo": havendo várias contas da rede, vale a de melhor estado. */
const STATE_ORDER: readonly AccountState[] = [
  'connected',
  'expiring',
  'error',
  'revoked',
  'disconnected',
];

/** Estado da rede no projeto: o melhor entre as contas dela; sem conta, desconectada. */
export function stateOf(data: Platforms | undefined, platform: ConnectablePlatform): AccountState {
  const states = (data?.accounts ?? [])
    .filter((account) => account.platform === platform)
    .map((account) => account.status);
  return STATE_ORDER.find((state) => states.includes(state)) ?? 'disconnected';
}

/** Contas e cotas do projeto; `refetchInterval` liga o polling. */
export function usePlatformAccounts(projectId: string, refetchInterval: Interval = false) {
  return api.useQuery(
    'get',
    PLATFORMS_PATH,
    { params: { path: { project_id: projectId } } },
    {
      enabled: projectId !== '',
      retry: false,
      refetchInterval:
        typeof refetchInterval === 'function'
          ? (query) => refetchInterval(query.state.data)
          : refetchInterval,
    },
  );
}

type Phase = 'idle' | 'connecting' | 'timeout';
export type StartError = 'relay' | 'appMissing' | 'loginType' | 'generic';
export type DisconnectError = 'notConnected' | 'generic';

function errorCode(error: unknown): string | null {
  const code = (error as { code?: unknown } | null)?.code;
  return typeof code === 'string' ? code : null;
}

function startErrorOf(error: unknown): StartError {
  switch (errorCode(error)) {
    case 'oauth.relay_not_configured':
      return 'relay';
    case 'meta.app_not_configured':
    case 'tiktok.client_not_configured':
      return 'appMissing';
    case 'instagram.login_type':
      return 'loginType';
    default:
      return 'generic';
  }
}

export function useNetworkConnection(projectId: string, platform: ConnectablePlatform) {
  const queryClient = useQueryClient();
  const [phase, setPhase] = useState<Phase>('idle');
  const [authorizeUrl, setAuthorizeUrl] = useState<string | null>(null);
  const [badUrl, setBadUrl] = useState(false);
  const [loginType, setLoginType] = useState<InstagramLoginType | ''>('');
  const [loginTypeMissing, setLoginTypeMissing] = useState(false);
  const [justDisconnected, setJustDisconnected] = useState(false);

  const accounts = usePlatformAccounts(projectId, (data) =>
    phase === 'connecting' && stateOf(data, platform) !== 'connected' ? NETWORK_POLL_MS : false,
  );
  const start = api.useMutation('post', START_PATH);
  const disconnect = api.useMutation('post', DISCONNECT_PATH, {
    onSettled: () => queryClient.invalidateQueries({ queryKey: ['get', PLATFORMS_PATH] }),
  });

  const state = stateOf(accounts.data, platform);
  // Conectou durante a espera: o polling para e a tela avisa, sem setState em efeito.
  const waiting = phase === 'connecting' && state !== 'connected';
  const justConnected = phase === 'connecting' && state === 'connected';

  // Limite de tempo da espera.
  useEffect(() => {
    if (!waiting) return undefined;
    const timer = setTimeout(() => {
      setPhase('timeout');
    }, NETWORK_CONNECT_TIMEOUT_MS);
    return () => {
      clearTimeout(timer);
    };
  }, [waiting]);

  const connect = () => {
    setBadUrl(false);
    setJustDisconnected(false);
    if (platform === 'instagram' && loginType === '') {
      setLoginTypeMissing(true);
      return;
    }
    setLoginTypeMissing(false);
    start.mutate(
      {
        params: { path: { project_id: projectId, platform } },
        ...(platform === 'instagram' ? { body: { login_type: loginType } } : {}),
      },
      {
        onSuccess: (data) => {
          const url = (data as { authorize_url?: unknown }).authorize_url;
          if (!isAuthorizeUrlFor(platform, url)) {
            setBadUrl(true);
            return;
          }
          setAuthorizeUrl(url);
          setPhase('connecting');
          window.open(url, '_blank', 'noopener,noreferrer');
        },
      },
    );
  };

  const cancel = () => {
    setPhase('idle');
    setAuthorizeUrl(null);
  };

  const confirmDisconnect = () => {
    cancel();
    setJustDisconnected(false);
    disconnect.mutate(
      { params: { path: { project_id: projectId, platform } } },
      {
        onSuccess: () => {
          setJustDisconnected(true);
        },
      },
    );
  };

  const disconnectError: DisconnectError | null = disconnect.isError
    ? errorCode(disconnect.error) === 'oauth.not_connected'
      ? 'notConnected'
      : 'generic'
    : null;

  return {
    accounts,
    state,
    phase,
    waiting,
    justConnected,
    justDisconnected,
    authorizeUrl,
    badUrl,
    loginType,
    setLoginType: (value: InstagramLoginType) => {
      setLoginType(value);
      setLoginTypeMissing(false);
    },
    loginTypeMissing,
    starting: start.isPending,
    startError: start.isError ? startErrorOf(start.error) : null,
    connect,
    cancel,
    disconnecting: disconnect.isPending,
    disconnectError,
    confirmDisconnect,
  };
}
