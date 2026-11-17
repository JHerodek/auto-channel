// Cliente tipado gerado a partir do contrato OpenAPI do backend (docs/FRONTEND.md §8).
// Os tipos vêm de `schema.d.ts` (gerado por `pnpm gen:api`); não edite esse arquivo.
import createFetchClient from 'openapi-fetch';
import createClient from 'openapi-react-query';
import type { paths } from './schema';

// Requests exigem URL absoluta: usa a origem da página (o Vite faz o proxy de /api).
// `fetch` é resolvido a cada chamada, para os testes poderem substituí-lo.
const fetchClient = createFetchClient<paths>({
  baseUrl: window.location.origin,
  credentials: 'include',
  fetch: (request) => globalThis.fetch(request),
});

export const api = createClient(fetchClient);
export { fetchClient };
