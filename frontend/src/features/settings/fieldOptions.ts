/**
 * Campos que são enumerações no backend (`Literal[...]` em settings/schemas.py): a tela mostra uma
 * lista de escolha em vez de texto livre, que só levaria a um erro 422 ao digitar errado.
 */
export const FIELD_OPTIONS: Record<string, readonly string[]> = {
  'ai.provider': ['gemini', 'openai_compat'],
  'voice.provider': ['edge', 'piper'],
  'video.resolution': ['720p', '1080p'],
};

export function optionsFor(namespace: string, key: string): readonly string[] | undefined {
  return FIELD_OPTIONS[`${namespace}.${key}`];
}
