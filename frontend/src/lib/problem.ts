/** Erro de uma resposta `problem+json` (RFC 9457): carrega o objeto original e um título legível. */
export class ProblemError extends Error {
  readonly problem: unknown;

  constructor(problem: unknown) {
    const title = (problem as { title?: unknown } | null)?.title;
    super(typeof title === 'string' ? title : 'Falha na requisição');
    this.name = 'ProblemError';
    this.problem = problem;
  }
}

/** Lança `ProblemError` se a resposta do cliente OpenAPI trouxe erro. */
export function throwIfProblem(error: unknown): void {
  if (error) throw new ProblemError(error);
}
