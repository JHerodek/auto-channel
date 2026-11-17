// Cliente tipado gerado a partir do contrato OpenAPI do backend (docs/FRONTEND.md §8).
// Os tipos vêm de `schema.d.ts` (gerado por `pnpm gen:api`); não edite esse arquivo.
import createFetchClient from 'openapi-fetch';
import createClient from 'openapi-react-query';
import type { paths } from './schema';

/** A sessão de login expirou (ou foi revogada) com o app aberto: a guarda leva a /login. */
export const SESSION_EXPIRED_EVENT = 'ac:session-expired';

// Requests exigem URL absoluta: usa a origem da página (o Vite faz o proxy de /api).
// `fetch` é resolvido a cada chamada, para os testes poderem substituí-lo.
const fetchClient = createFetchClient<paths>({
  baseUrl: window.location.origin,
  credentials: 'include',
  fetch: (request) => globalThis.fetch(request),
});

// Qualquer chamada (consulta ou mutação) que receba 401 `auth.session_required` avisa o app.
// Sem isso, com o login ligado e a sessão expirada, as telas ficariam vazias em silêncio.
fetchClient.use({
  async onResponse({ response }) {
    if (response.status !== 401) return undefined;
    const body = (await response
      .clone()
      .json()
      .catch(() => null)) as { code?: string } | null;
    if (body?.code === 'auth.session_required') {
      window.dispatchEvent(new Event(SESSION_EXPIRED_EVENT));
    }
    return undefined;
  },
});

export const api = createClient(fetchClient);
export { fetchClient };
