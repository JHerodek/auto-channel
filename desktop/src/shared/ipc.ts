// Fonte única dos canais IPC. Canal novo entra aqui e na interface tipada.
export const IPC = {
  quit: "app:quit",
  version: "app:version",
  retryBackend: "backend:retry",
  openLogs: "logs:open",
  setAutoStart: "autostart:set",
  gpuInfo: "gpu:info",
  repair: "backend:repair",
  legalText: "legal:read",
  createShortcut: "components:create-shortcut",
  componentsState: "components:state",
  agentStatus: "agent:status",
  agentConfigure: "agent:configure",
} as const;

export interface AutochannelApi {
  quit(): Promise<void>;
  version(): Promise<string>;
  /** Tela de erro: tenta iniciar o backend de novo. */
  retryBackend(): Promise<void>;
  /** Abre a pasta de logs no explorador de arquivos. */
  openLogs(): Promise<void>;
  /** Liga ou desliga abrir com o Windows (só o app instalado). */
  setAutoStart(enabled: boolean): Promise<void>;
  /** GPU NVIDIA e VRAM (sem erro: `vendor: "unknown"` quando não há). */
  gpuInfo(): Promise<GpuInfo>;
  /** Reparo pelo app: confirma, para o backend, roda `--repair` e reinicia o backend. */
  repair(): Promise<RepairOutcome>;
  /** Texto de um documento legal empacotado (lista fixa de nomes). */
  legalText(name: LegalName): Promise<string>;
  /** Cria o atalho na área de trabalho (só no app instalado). Devolve o caminho do atalho. */
  createShortcut(): Promise<string>;
  /** Atalho na área de trabalho e "Iniciar com o Windows". */
  componentsState(): Promise<{ shortcut: boolean; autoStart: boolean }>;
  /** Modo agente (F6-T05): estado atual, sem nenhum segredo. */
  agentStatus(): Promise<AgentStatus>;
  /** Modo agente: liga ou desliga e grava URL e, se informados, token e chave (cifrados). */
  agentConfigure(input: AgentConfigureInput): Promise<AgentStatus>;
}

export interface AgentStatus {
  enabled: boolean;
  url: string;
  state: "stopped" | "running" | "failed";
  detail: string;
  /** Há token e chave guardados (o valor nunca sai do processo principal). */
  hasSecrets: boolean;
}

export interface AgentConfigureInput {
  enabled: boolean;
  url: string;
  /** Vazio ou ausente mantém o token guardado. */
  token?: string;
  /** Chave de assinatura em base64. Vazio ou ausente mantém a guardada. */
  signingKey?: string;
}

export type RepairOutcome =
  { status: "cancelled" } | { status: "done"; exitCode: number; logPath: string | null };

export const LEGAL_NAMES = ["LICENSE", "NOTICE", "THIRD_PARTY_NOTICES.md"] as const;
export type LegalName = (typeof LEGAL_NAMES)[number];

export type GpuInfo = { vendor: "nvidia"; name: string; vramMb: number } | { vendor: "unknown" };
