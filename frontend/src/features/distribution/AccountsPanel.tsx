/** Cartões de conta com cota (F5-T11 passo 3): status, barra de cota e avisos por rede. */

export interface AccountRow {
  id: string;
  platform: string;
  label: string;
  status: string;
  capabilities: Record<string, unknown>;
  quota: { used: number; limit: number; resets_at: string | null } | null;
}

const STATUS_TEXT: Record<string, string> = {
  connected: 'Conectada',
  expiring: 'Expirando',
  error: 'Com erro',
  revoked: 'Revogada',
  disconnected: 'Desconectada',
};

const PLATFORM_NAME: Record<string, string> = {
  youtube: 'YouTube',
  tiktok: 'TikTok',
  instagram: 'Instagram',
  facebook: 'Facebook',
};

export function AccountsPanel({ accounts }: { accounts: AccountRow[] }) {
  if (accounts.length === 0) return null;
  return (
    <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3" aria-label="Contas conectadas">
      {accounts.map((account) => (
        <li key={account.id} className="card space-y-2 p-4">
          <p className="font-medium">
            {PLATFORM_NAME[account.platform] ?? account.platform}: {account.label}
          </p>
          <p className="text-sm">{STATUS_TEXT[account.status] ?? account.status}</p>
          {account.quota ? <QuotaBar quota={account.quota} /> : null}
          {account.platform === 'tiktok' && account.capabilities.public_post !== true ? (
            <p className="text-sm text-warning-fg">
              Seus posts ficam privados até a auditoria do TikTok.
            </p>
          ) : null}
          {account.capabilities.native_schedule !== true ? (
            <p className="text-sm text-muted">
              Esta rede não agenda sozinha: o app precisa estar aberto no horário.
            </p>
          ) : null}
        </li>
      ))}
    </ul>
  );
}

function QuotaBar({ quota }: { quota: NonNullable<AccountRow['quota']> }) {
  const percent = quota.limit > 0 ? Math.min(100, Math.round((quota.used / quota.limit) * 100)) : 0;
  const reset = quota.resets_at
    ? `reinicia às ${new Date(quota.resets_at).toLocaleTimeString('pt-BR', { hour: '2-digit', minute: '2-digit' })}`
    : 'cota disponível';
  return (
    <div className="space-y-1">
      <div
        role="progressbar"
        aria-label="Cota usada"
        aria-valuemin={0}
        aria-valuemax={quota.limit}
        aria-valuenow={quota.used}
        className="h-2 w-full overflow-hidden rounded bg-muted/30"
      >
        <div className="h-full bg-accent" style={{ width: `${String(percent)}%` }} />
      </div>
      <p className="text-xs text-muted">
        {`${String(quota.used)} de ${String(quota.limit)} publicações; ${reset}`}
      </p>
    </div>
  );
}
