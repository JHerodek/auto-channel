import { z } from "zod";

/** Trabalho que a saída interrompe: render em andamento e envio agendado para publicação. */
export const WORK_QUERIES = [
  "/api/v1/jobs?status=leased&limit=1",
  "/api/v1/jobs?type=publish.upload&status=queued&limit=1",
] as const;

const JobPageSchema = z.object({ items: z.array(z.unknown()) });

export type QuitChoice = "background" | "quit" | "cancel";

export interface WorkCheckInput {
  baseUrl: string;
  token: string;
  fetch: typeof globalThis.fetch;
}

/**
 * Há trabalho em andamento? Qualquer falha (rede, resposta inesperada) conta como "há trabalho":
 * na dúvida, o app pergunta antes de sair.
 */
export async function hasActiveWork(input: WorkCheckInput): Promise<boolean> {
  try {
    for (const query of WORK_QUERIES) {
      const response = await input.fetch(`${input.baseUrl}${query}`, {
        headers: { Authorization: `Bearer ${input.token}` },
        // Backend que aceita a conexão e não responde não pode travar a saída: o tempo esgota e a pergunta aparece.
        signal: AbortSignal.timeout(3000),
        redirect: "error",
      });
      if (!response.ok) return true;
      const page = JobPageSchema.safeParse(await response.json());
      if (!page.success || page.data.items.length > 0) return true;
    }
    return false;
  } catch {
    return true;
  }
}

export interface QuitDeps {
  hasWork: () => Promise<boolean>;
  confirm: () => Promise<QuitChoice>;
  quit: () => Promise<void>;
}

/**
 * Sai do app. Sem trabalho, sai direto. Com trabalho, pergunta antes.
 * Devolve o que aconteceu: "quit", "continue" (segue em segundo plano) ou "cancel".
 */
export async function requestQuit(deps: QuitDeps): Promise<"quit" | "continue" | "cancel"> {
  if (!(await deps.hasWork())) {
    await deps.quit();
    return "quit";
  }
  const choice = await deps.confirm();
  if (choice === "quit") {
    await deps.quit();
    return "quit";
  }
  return choice === "background" ? "continue" : "cancel";
}
