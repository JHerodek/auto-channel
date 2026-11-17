import { NamespaceForm } from './NamespaceForm';

export function AiSettingsPage() {
  return <NamespaceForm namespace="ai" title="Modelos de IA" />;
}

export function VoiceSettingsPage() {
  return <NamespaceForm namespace="voice" title="Vozes" />;
}

export function RenderSettingsPage() {
  return <NamespaceForm namespace="render" title="Renderização" />;
}

export function StorageSettingsPage() {
  return <NamespaceForm namespace="storage" title="Armazenamento" />;
}
