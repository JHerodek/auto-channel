import { t } from '@/lib/i18n';

/** Erro de uma resposta `problem+json` (RFC 9457): carrega o objeto original e um título legível. */
export class ProblemError extends Error {
  readonly problem: unknown;

  constructor(problem: unknown) {
    const title = (problem as { title?: unknown } | null)?.title;
    super(typeof title === 'string' ? title : t('problem.generic'));
    this.name = 'ProblemError';
    this.problem = problem;
  }
}

/**
 * Título legível de um erro de API: `ProblemError` ou o corpo `problem+json` cru (como o
 * `openapi-react-query` entrega). Devolve null quando não há título (erro de rede, por exemplo).
 */
export function problemMessage(error: unknown): string | null {
  if (error instanceof ProblemError) return error.message;
  const title = (error as { title?: unknown } | null)?.title;
  return typeof title === 'string' && title ? title : null;
}

/** Lança `ProblemError` se a resposta do cliente OpenAPI trouxe erro. */
export function throwIfProblem(error: unknown): void {
  if (error) throw new ProblemError(error);
}
