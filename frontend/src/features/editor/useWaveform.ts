// Picos da forma de onda do áudio mestre (F3-T14, passo 3), lidos do asset JSON pelo TanStack Query.
import { useQuery } from '@tanstack/react-query';

/** Extrai `peaks` (0–255) do JSON de forma de onda; formato inválido vira `null`. */
export function peaksOf(data: unknown): number[] | null {
  if (typeof data !== 'object' || data === null) return null;
  const peaks = (data as { peaks?: unknown }).peaks;
  if (!Array.isArray(peaks)) return null;
  return peaks.filter((value): value is number => typeof value === 'number');
}

export function useWaveform(projectId: string, assetId: string | null | undefined) {
  return useQuery({
    queryKey: ['waveform', projectId, assetId],
    enabled: projectId !== '' && !!assetId,
    queryFn: async (): Promise<number[] | null> => {
      const response = await fetch(
        `/api/v1/projects/${projectId}/assets/${assetId ?? ''}/content`,
        {
          credentials: 'include',
        },
      );
      if (!response.ok) throw new Error(`waveform ${String(response.status)}`);
      return peaksOf((await response.json()) as unknown);
    },
  });
}
