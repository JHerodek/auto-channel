import { useId, useState } from 'react';

import { api } from '@/api/client';
import { t } from '@/lib/i18n';

const NAME_PATTERN = /^[a-z0-9][a-z0-9-]{1,62}$/;

interface CreateAgentDialogProps {
  onClose: () => void;
}

/**
 * Criação de agente. O token e a chave de assinatura vêm só nesta resposta: ficam no estado
 * deste diálogo e somem quando ele fecha (desmontagem + `reset` da mutação).
 */
export function CreateAgentDialog({ onClose }: CreateAgentDialogProps) {
  const titleId = useId();
  const nameId = useId();
  const slotsId = useId();
  const [name, setName] = useState('');
  const [slots, setSlots] = useState(1);
  const [saved, setSaved] = useState(false);
  const create = api.useMutation('post', '/api/v1/agents');
  const secrets = create.data;
  const nameValid = NAME_PATTERN.test(name);

  function close() {
    create.reset();
    onClose();
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-scrim p-4">
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        className="w-full max-w-lg rounded-[var(--radius-card)] border border-border bg-surface p-5 text-text"
      >
        <h2 id={titleId} className="text-lg font-semibold">
          {secrets ? t('agents.secrets.title') : t('agents.create.title')}
        </h2>

        {secrets ? (
          <div className="mt-3 space-y-4 text-sm">
            <p role="alert" className="text-warning-fg">
              {t('agents.secrets.warning')}
            </p>
            <SecretLine label={t('agents.secrets.token')} value={secrets.token} />
            <SecretLine label={t('agents.secrets.signingKey')} value={secrets.signing_key} />
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={saved}
                onChange={(event) => {
                  setSaved(event.target.checked);
                }}
              />
              <span>{t('agents.secrets.saved')}</span>
            </label>
            <div className="flex justify-end">
              <button
                type="button"
                disabled={!saved}
                onClick={close}
                className="rounded-[var(--radius-control)] bg-accent px-3 py-1.5 text-sm text-white disabled:opacity-50"
              >
                {t('agents.secrets.close')}
              </button>
            </div>
          </div>
        ) : (
          <form
            className="mt-3 space-y-4 text-sm"
            onSubmit={(event) => {
              event.preventDefault();
              if (!nameValid) return;
              create.mutate({
                body: { name, capabilities: ['ffmpeg'], slots },
              });
            }}
          >
            <div>
              <label htmlFor={nameId} className="block font-medium">
                {t('agents.create.name')}
              </label>
              <input
                id={nameId}
                value={name}
                onChange={(event) => {
                  setName(event.target.value);
                }}
                autoComplete="off"
                className="mt-1 w-full rounded-[var(--radius-control)] border border-border bg-bg px-2 py-1"
                aria-describedby={`${nameId}-hint`}
              />
              <p id={`${nameId}-hint`} className="mt-1 text-muted">
                {t('agents.create.nameHint')}
              </p>
            </div>
            <div>
              <label htmlFor={slotsId} className="block font-medium">
                {t('agents.create.slots')}
              </label>
              <select
                id={slotsId}
                value={slots}
                onChange={(event) => {
                  setSlots(Number(event.target.value));
                }}
                className="mt-1 rounded-[var(--radius-control)] border border-border bg-bg px-2 py-1"
              >
                {[1, 2, 3, 4].map((value) => (
                  <option key={value} value={value}>
                    {value}
                  </option>
                ))}
              </select>
            </div>
            {create.isError ? (
              <p role="alert" className="text-danger-fg">
                {t('agents.create.error')}
              </p>
            ) : null}
            <div className="flex justify-end gap-2">
              <button
                type="button"
                onClick={onClose}
                className="rounded-[var(--radius-control)] border border-border px-3 py-1.5"
              >
                {t('confirm.cancel')}
              </button>
              <button
                type="submit"
                disabled={!nameValid || create.isPending}
                className="rounded-[var(--radius-control)] bg-accent px-3 py-1.5 text-white disabled:opacity-50"
              >
                {t('agents.create.submit')}
              </button>
            </div>
          </form>
        )}
      </div>
    </div>
  );
}

function SecretLine({ label, value }: { label: string; value: string }) {
  const [copied, setCopied] = useState<'ok' | 'error' | null>(null);
  const fieldId = useId();

  async function copy() {
    try {
      await navigator.clipboard.writeText(value);
      setCopied('ok');
    } catch {
      setCopied('error');
    }
  }

  return (
    <div>
      <label htmlFor={fieldId} className="block font-medium">
        {label}
      </label>
      <div className="mt-1 flex gap-2">
        <input
          id={fieldId}
          readOnly
          value={value}
          className="min-w-0 flex-1 rounded-[var(--radius-control)] border border-border bg-bg px-2 py-1 font-mono text-xs"
        />
        <button
          type="button"
          onClick={() => {
            void copy();
          }}
          className="rounded-[var(--radius-control)] border border-border px-3 py-1"
        >
          {t('agents.secrets.copy')}
        </button>
      </div>
      <p role="status" className="mt-1 text-muted">
        {copied === 'ok' ? t('agents.secrets.copied') : null}
        {copied === 'error' ? t('agents.secrets.copyError') : null}
      </p>
    </div>
  );
}
