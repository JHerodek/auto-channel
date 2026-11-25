// Configurações de vídeo por IA (F3-T26, passo 3): testar a conexão com o ComfyUI.
// O teste só lê (GET /system_stats); aviso de VRAM baixa não impede salvar nada.
import { useState, type FormEvent } from 'react';

import { api } from '@/api/client';
import { t } from '@/lib/i18n';

import { AutoRules } from './AutoRules';

const WORKFLOWS = ['wan22_5b_t2v@v1'] as const;

export interface ComfyReport {
  reachable: boolean;
  version: string | null;
  devices: { name: string; vram_total_mb: number; vram_free_mb: number }[];
  workflow_ok: boolean;
  warnings: string[];
  hint: string | null;
}

export function VideoGenSettingsPage() {
  const [url, setUrl] = useState('http://127.0.0.1:8188');
  const [workflow, setWorkflow] = useState<(typeof WORKFLOWS)[number]>(WORKFLOWS[0]);
  const check = api.useMutation('post', '/api/v1/settings/video_gen/actions/test-comfyui');

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (url.trim() !== '') {
      check.mutate({ body: { url: url.trim(), workflow, allow_remote: false } });
    }
  }

  // O contrato tipa a resposta como um dicionário solto: valida o mínimo antes de exibir.
  const report = readReport(check.data);
  return (
    <section aria-labelledby="video-gen-title" className="flex flex-col gap-4">
      <h2 id="video-gen-title" className="text-lg font-medium">
        {t('settings.video.title')}
      </h2>
      <form onSubmit={submit} className="flex flex-col gap-3 md:max-w-xl">
        <label className="flex flex-col gap-1 text-sm text-muted">
          {t('settings.video.comfy.url')}
          <input
            type="url"
            value={url}
            onChange={(event) => {
              setUrl(event.target.value);
            }}
            className="rounded-md border border-border bg-bg px-3 py-2 text-text"
          />
        </label>
        <label className="flex flex-col gap-1 text-sm text-muted">
          {t('settings.video.comfy.workflow')}
          <select
            value={workflow}
            onChange={(event) => {
              setWorkflow(event.target.value as (typeof WORKFLOWS)[number]);
            }}
            className="rounded-md border border-border bg-bg px-3 py-2 text-text"
          >
            {WORKFLOWS.map((name) => (
              <option key={name} value={name}>
                {name}
              </option>
            ))}
          </select>
        </label>
        <div>
          <button
            type="submit"
            disabled={check.isPending || url.trim() === ''}
            className="rounded-[var(--radius-control)] border border-border px-3 py-1.5 text-sm text-text disabled:opacity-50"
          >
            {t('settings.video.comfy.test')}
          </button>
        </div>
      </form>

      {check.isError ? (
        <p role="alert" className="text-sm text-danger-fg">
          {t('settings.video.comfy.testFailed')}
        </p>
      ) : null}

      {report ? <ComfyResult report={report} /> : null}

      <AutoRules />
    </section>
  );
}

function ComfyResult({ report }: { report: ComfyReport }) {
  if (!report.reachable) {
    return (
      <p role="status" className="text-sm text-danger-fg">
        <span aria-hidden="true">✖ </span>
        {t('settings.video.comfy.unreachable')}. {report.hint ?? ''}
      </p>
    );
  }
  return (
    <div role="status" className="flex flex-col gap-2 text-sm">
      <p>
        <span aria-hidden="true">✔ </span>
        {t('settings.video.comfy.reachable')}
        {report.version ? ` · ComfyUI ${report.version}` : ''}
      </p>
      {report.devices.map((device) => (
        <p key={device.name} className="text-muted">
          {t('settings.video.comfy.gpu')}: {device.name} · {t('settings.video.comfy.vramFree')}{' '}
          {String(Math.round(device.vram_free_mb / 1024))} GB /{' '}
          {String(Math.round(device.vram_total_mb / 1024))} GB
        </p>
      ))}
      {report.warnings.includes('low_vram') ? (
        <p className="text-danger-fg">
          <span aria-hidden="true">⚠ </span>
          {t('settings.video.comfy.lowVram')}
        </p>
      ) : null}
      {!report.workflow_ok && report.hint ? <p className="text-danger-fg">{report.hint}</p> : null}
    </div>
  );
}

function readReport(data: Record<string, unknown> | undefined): ComfyReport | undefined {
  if (data === undefined || typeof data.reachable !== 'boolean') return undefined;
  return {
    reachable: data.reachable,
    version: typeof data.version === 'string' ? data.version : null,
    devices: Array.isArray(data.devices) ? (data.devices as ComfyReport['devices']) : [],
    workflow_ok: data.workflow_ok === true,
    warnings: Array.isArray(data.warnings) ? (data.warnings as string[]) : [],
    hint: typeof data.hint === 'string' ? data.hint : null,
  };
}
