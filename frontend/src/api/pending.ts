// Chamadas da F3 para endpoints que ainda não estão em `schema.d.ts`.
// TODO(F3): trocar por api.useQuery/api.useMutation tipados quando `pnpm gen:api` incluir esses endpoints.
import { t } from '@/lib/i18n';
import { ProblemError } from '@/lib/problem';

export type Method = 'GET' | 'POST' | 'PATCH' | 'DELETE';

interface RequestOptions {
  body?: unknown;
  form?: FormData;
}

/** Chamada JSON à API local (mesma origem, cookie de sessão). Erros viram `ProblemError` com o `title`. */
function parseJson(text: string): unknown {
  if (!text) return null;
  try {
    return JSON.parse(text) as unknown;
  } catch {
    return null;
  }
}

export async function apiRequest<T>(
  method: Method,
  path: string,
  options: RequestOptions = {},
): Promise<T> {
  const headers: Record<string, string> = {};
  let body: BodyInit | null = null;
  if (options.form) {
    body = options.form;
  } else if (options.body !== undefined) {
    headers['content-type'] = 'application/json';
    body = JSON.stringify(options.body);
  }
  const response = await fetch(path, { method, credentials: 'include', headers, body });
  const text = await response.text();
  const data = parseJson(text);
  if (!response.ok) {
    throw new ProblemError(data ?? { title: t('problem.generic') });
  }
  return data as T;
}
