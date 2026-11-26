import { useState } from 'react';

import { api } from '@/api/client';
import { ConfirmDialog } from '@/components/ConfirmDialog';
import { t } from '@/lib/i18n';

import { CreateAgentDialog } from './CreateAgentDialog';

/** Agentes de render (F6-T01b). Só aparece no perfil `hybrid`; nos outros perfis não existe. */
export function AgentsPanel() {
  const status = api.useQuery('get', '/api/v1/system/status');
  const agents = api.useQuery(
    'get',
    '/api/v1/agents',
    {},
    { enabled: status.data?.deploy_profile === 'hybrid' },
  );
  const revoke = api.useMutation('post', '/api/v1/agents/{agent_id}/actions/revoke');
  const [creating, setCreating] = useState(false);
  const [revoking, setRevoking] = useState<{ id: string; name: string } | null>(null);

  if (status.data?.deploy_profile !== 'hybrid') return null;
  const rows = agents.data ?? [];

  return (
    <section aria-labelledby="agents-title" className="space-y-2">
      <div className="flex items-center justify-between">
        <h2 id="agents-title" className="text-base font-semibold">
          {t('agents.title')}
        </h2>
        {!creating ? (
          <button type="button" className="btn-primary" onClick={() => { setCreating(true); }}>
            {t('agents.new')}
          </button>
        ) : null}
      </div>
      {creating ? <CreateAgentDialog onClose={() => { setCreating(false); }} /> : null}
      {rows.length === 0 ? (
        <p className="text-sm text-muted">{t('agents.empty')}</p>
      ) : (
        <table className="w-full text-sm" aria-label={t('agents.title')}>
          <thead>
            <tr>
              <th scope="col">{t('agents.col.name')}</th>
              <th scope="col">{t('agents.col.os')}</th>
              <th scope="col">{t('agents.col.gpu')}</th>
              <th scope="col">{t('agents.col.version')}</th>
              <th scope="col">{t('agents.col.slots')}</th>
              <th scope="col">{t('agents.col.status')}</th>
              <th scope="col">
                <span className="sr-only">{t('agents.col.actions')}</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.map((agent) => (
              <tr key={agent.id}>
                <td>{agent.name}</td>
                <td>{agent.os ?? '—'}</td>
                <td>{agent.gpu ?? '—'}</td>
                <td>{agent.version ?? '—'}</td>
                <td>{agent.slots}</td>
                <td>{t(`agents.status.${agent.status}`)}</td>
                <td>
                  {agent.status !== 'revoked' ? (
                    <button
                      type="button"
                      className="btn-ghost"
                      onClick={() => { setRevoking({ id: agent.id, name: agent.name }); }}
                    >
                      {t('agents.revoke')}
                    </button>
                  ) : null}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <ConfirmDialog
        open={revoking !== null}
        title={t('agents.revokeTitle')}
        description={t('agents.revokeDescription').replace('{name}', revoking?.name ?? '')}
        confirmLabel={t('agents.revokeConfirm')}
        danger
        onCancel={() => { setRevoking(null); }}
        onConfirm={() => {
          if (revoking) {
            revoke.mutate({ params: { path: { agent_id: revoking.id } } });
          }
          setRevoking(null);
        }}
      />
    </section>
  );
}
