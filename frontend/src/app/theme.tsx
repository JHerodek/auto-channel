import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';
import type { ReactNode } from 'react';

import { api, fetchClient } from '@/api/client';

export type ThemeMode = 'light' | 'dark' | 'system';

const CACHE_KEY = 'ac-theme';

/** Aplica ou remove a classe `dark` em <html> conforme o modo e a preferência do sistema. */
export function applyTheme(mode: ThemeMode): void {
  const prefersDark = window.matchMedia('(prefers-color-scheme: dark)').matches;
  const dark = mode === 'dark' || (mode === 'system' && prefersDark);
  document.documentElement.classList.toggle('dark', dark);
}

function readCache(): ThemeMode | null {
  try {
    const value = window.localStorage.getItem(CACHE_KEY);
    return value === 'light' || value === 'dark' || value === 'system' ? value : null;
  } catch {
    return null;
  }
}

function writeCache(mode: ThemeMode): void {
  try {
    window.localStorage.setItem(CACHE_KEY, mode);
  } catch {
    // Cache é só dica para evitar flash; sem ele o tema continua valendo.
  }
}

interface ThemeContextValue {
  mode: ThemeMode;
  setMode: (mode: ThemeMode) => void;
}

const ThemeContext = createContext<ThemeContextValue | null>(null);

export function ThemeProvider({ children }: { children: ReactNode }) {
  // Preferência local (cache) e a da API: a API é a fonte da verdade; o cache só evita flash.
  const [cached] = useState<ThemeMode>(() => readCache() ?? 'system');
  const [override, setOverride] = useState<ThemeMode | null>(null);
  const me = api.useQuery('get', '/api/v1/me');
  const mode: ThemeMode = override ?? me.data?.theme ?? cached;

  useEffect(() => {
    applyTheme(mode);
    if (mode !== 'system') return undefined;
    const media = window.matchMedia('(prefers-color-scheme: dark)');
    const listener = () => {
      applyTheme('system');
    };
    media.addEventListener('change', listener);
    return () => {
      media.removeEventListener('change', listener);
    };
  }, [mode]);

  const setMode = useCallback((next: ThemeMode) => {
    setOverride(next);
    writeCache(next);
    void fetchClient.PATCH('/api/v1/me', { body: { theme: next } });
  }, []);

  const value = useMemo(() => ({ mode, setMode }), [mode, setMode]);
  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>;
}

export function useTheme(): ThemeContextValue {
  const context = useContext(ThemeContext);
  if (!context) throw new Error('useTheme precisa de ThemeProvider');
  return context;
}
