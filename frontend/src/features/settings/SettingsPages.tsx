import { z } from 'zod';

import { NamespaceForm } from '@/features/settings/NamespaceForm';
import { t } from '@/lib/i18n';

const aiSchema = z.object({
  provider: z.enum(['gemini', 'openai_compat']),
  model: z.string().min(1, 'Informe o modelo.'),
  temperature: z.number().min(0).max(2),
});

const voiceSchema = z.object({
  provider: z.enum(['edge', 'piper']),
  voice: z.string(),
  speed: z.number().min(0.5).max(2),
});

const renderSchema = z.object({
  preset: z.string().min(1),
  slots: z.number().int().min(1).max(4),
});

const storageSchema = z.object({
  quota_gb: z.number().int().min(1).max(1000),
});

export function ModelsPage() {
  return (
    <NamespaceForm
      namespace="ai"
      title={t('settings.models.title')}
      schema={aiSchema}
      defaults={{ provider: 'gemini', model: 'gemini-flash-latest', temperature: 0.7 }}
      fields={[
        {
          name: 'provider',
          label: 'Provedor',
          kind: 'select',
          options: ['gemini', 'openai_compat'],
        },
        { name: 'model', label: 'Modelo', kind: 'text' },
        { name: 'temperature', label: 'Temperatura', kind: 'number' },
      ]}
    />
  );
}

export function VoicesPage() {
  return (
    <NamespaceForm
      namespace="voice"
      title={t('settings.voices.title')}
      schema={voiceSchema}
      defaults={{ provider: 'edge', voice: '', speed: 1 }}
      fields={[
        { name: 'provider', label: 'Motor de voz', kind: 'select', options: ['edge', 'piper'] },
        { name: 'voice', label: 'Voz', kind: 'text' },
        { name: 'speed', label: 'Velocidade', kind: 'number' },
      ]}
    />
  );
}

export function RenderPage() {
  return (
    <NamespaceForm
      namespace="render"
      title={t('settings.render.title')}
      schema={renderSchema}
      defaults={{ preset: 'veryfast', slots: 1 }}
      fields={[
        { name: 'preset', label: 'Preset do encoder', kind: 'text' },
        { name: 'slots', label: 'Renders simultâneos', kind: 'number' },
      ]}
    />
  );
}

export function StoragePage() {
  return (
    <NamespaceForm
      namespace="storage"
      title={t('settings.storage.title')}
      schema={storageSchema}
      defaults={{ quota_gb: 20 }}
      fields={[{ name: 'quota_gb', label: 'Cota de mídia (GB)', kind: 'number' }]}
    />
  );
}
