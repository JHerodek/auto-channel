import type { SupervisorState } from "./sidecar/supervisor";

/**
 * "Tentar de novo" só faz sentido quando o backend não está de pé nem a caminho: com ele iniciando,
 * reiniciando, rodando ou parando, um segundo `start()` mostraria um erro falso na tela.
 * Sem supervisor (ainda) também vale: o modo de desenvolvimento aponta para um backend externo.
 */
export function canStartBackend(state: SupervisorState | undefined): boolean {
  return state === undefined || state === "idle" || state === "failed";
}

/**
 * Faz chamadas simultâneas compartilharem a mesma execução (clique duplo em "Tentar de novo"):
 * a segunda recebe a promessa da primeira em vez de começar outra. Vale também para o intervalo
 * em que o supervisor ainda está `idle` (lendo a KEK, por exemplo).
 */
export function singleFlight<T>(fn: () => Promise<T>): () => Promise<T> {
  let running: Promise<T> | undefined;
  return () => {
    running ??= fn().finally(() => {
      running = undefined;
    });
    return running;
  };
}
