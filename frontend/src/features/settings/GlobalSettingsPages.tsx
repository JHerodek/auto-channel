import { t } from '@/lib/i18n';

import { NamespaceForm } from './NamespaceForm';

export function AiSettingsPage() {
  return <NamespaceForm namespace="ai" title={t('settings.title.ai')} />;
}

export function VoiceSettingsPage() {
  return <NamespaceForm namespace="voice" title={t('settings.title.voice')} />;
}

export function RenderSettingsPage() {
  return <NamespaceForm namespace="render" title={t('settings.title.render')} />;
}

export function StorageSettingsPage() {
  return <NamespaceForm namespace="storage" title={t('settings.title.storage')} />;
}
