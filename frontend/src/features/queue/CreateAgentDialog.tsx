import { useState } from 'react';

import { api } from '@/api/client';
import { t } from '@/lib/i18n';

interface CreatedAgent {
  id: string;
  name: string;
  token: string;
  signing_key: string;
}

interface CreateAgentDialogProps {
  onClose: () => void;
}

/**
 * Cria um agente. Token e chave de assinatura aparecem UMA vez; só saem da tela depois de
 * "Já guardei", como o código de recuperação (F0-T26). Nunca vão para armazenamento do navegador.
 */
export function CreateAgentDialog({ onClose }: CreateAgentDialogProps) {
  const [name, setName] = useState('');
  const [created, setCreated] = useState<CreatedAgent | null>(null);
  const [saved, setSaved] = useState(false);
  const create = api.useMutation('post', '/api/v1/agents');

  if (created) {
    return (
      <section
        aria-labelledby="agent-secrets-title"
        className="space-y-3 rounded-[var(--radius-control)] border border-border p-4"
      >
        <h3 id="agent-secrets-title" className="font-semibold">
          {t('agents.secretsTitle')}
        </h3>
        <p className="text-sm text-muted">{t('agents.secretsHint')}</p>
        <label className="block text-sm">
          {t('agents.tokenLabel')}
          <input readOnly className="mt-1 w-full font-mono" value={created.token} />
        </label>
        <label className="block text-sm">
          {t('agents.signingKeyLabel')}
          <input readOnly className="mt-1 w-full font-mono" value={created.signing_key} />
        </label>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={saved} onChange={(e) => { setSaved(e.target.checked); }} />
          {t('agents.savedConfirm')}
        </label>
        <button type="button" disabled={!saved} onClick={onClose} className="btn-primary">
          {t('agents.close')}
        </button>
      </section>
    );
  }

  return (
    <form
      className="space-y-3 rounded-[var(--radius-control)] border border-border p-4"
      onSubmit={(event) => {
        event.preventDefault();
        create.mutate(
          { body: { name, capabilities: ['ffmpeg'], slots: 1 } },
          { onSuccess: (data) => { setCreated(data); } },
        );
      }}
    >
      <label className="block text-sm">
        {t('agents.nameLabel')}
        <input
          required
          maxLength={64}
          value={name}
          onChange={(e) => { setName(e.target.value); }}
          className="mt-1 w-full"
        />
      </label>
      <div className="flex gap-2">
        <button type="submit" className="btn-primary" disabled={create.isPending}>
          {t('agents.create')}
        </button>
        <button type="button" onClick={onClose} className="btn-ghost">
          {t('agents.cancel')}
        </button>
      </div>
    </form>
  );
}
