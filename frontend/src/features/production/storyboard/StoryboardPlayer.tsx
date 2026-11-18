import { useEffect, useRef, useState } from 'react';
import type { KeyboardEvent } from 'react';

import type { components } from '@/api/schema';
import { t } from '@/lib/i18n';

export type StoryboardScene = components['schemas']['StoryboardSceneOut'];

interface StoryboardPlayerProps {
  scenes: StoryboardScene[];
}

/**
 * Toca as narrações em sequência com um único `<audio>`: ao terminar uma cena, o próximo áudio
 * entra e o cartão correspondente é destacado. Teclado: espaço (reproduzir/pausar), setas (cena).
 */
export function StoryboardPlayer({ scenes }: StoryboardPlayerProps) {
  const [current, setCurrent] = useState(0);
  const [playing, setPlaying] = useState(false);
  const audioRef = useRef<HTMLAudioElement>(null);
  const scene = scenes[current];
  const audioUrl = scene?.audio_url ?? null;

  useEffect(() => {
    const audio = audioRef.current;
    if (!audio) return;
    if (playing && audioUrl) {
      audio.play().catch(() => {
        setPlaying(false);
      }); // o navegador pode recusar sem gesto do usuário
    } else {
      audio.pause();
    }
  }, [current, playing, audioUrl]);

  if (scenes.length === 0) {
    return <p>{t('storyboard.empty')}</p>;
  }

  function goTo(index: number) {
    setCurrent(Math.min(Math.max(index, 0), scenes.length - 1));
  }

  function handleEnded() {
    if (current < scenes.length - 1) {
      setCurrent(current + 1);
    } else {
      setPlaying(false);
    }
  }

  function handleKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    if (event.key === ' ') {
      event.preventDefault();
      setPlaying((value) => !value);
    } else if (event.key === 'ArrowRight') {
      event.preventDefault();
      goTo(current + 1);
    } else if (event.key === 'ArrowLeft') {
      event.preventDefault();
      goTo(current - 1);
    }
  }

  return (
    <div
      role="region"
      aria-label={t('storyboard.label')}
      onKeyDown={handleKeyDown}
      className="flex flex-col gap-4"
    >
      <div className="flex items-center gap-2">
        <button
          type="button"
          onClick={() => {
            setPlaying((value) => !value);
          }}
        >
          {playing ? t('storyboard.pause') : t('storyboard.play')}
        </button>
        <button
          type="button"
          onClick={() => {
            goTo(current - 1);
          }}
          disabled={current === 0}
        >
          {t('storyboard.previous')}
        </button>
        <button
          type="button"
          onClick={() => {
            goTo(current + 1);
          }}
          disabled={current === scenes.length - 1}
        >
          {t('storyboard.next')}
        </button>
      </div>

      <div className="relative">
        {scene?.poster_url ? (
          <img
            src={scene.poster_url}
            alt=""
            className="aspect-video w-full rounded-md bg-surface object-cover"
          />
        ) : (
          <div className="aspect-video w-full rounded-md bg-surface" />
        )}
        <p aria-live="polite" className="mt-2 text-sm text-text">
          {scene
            ? `${t('storyboard.scene')} ${String(scene.position + 1)}: ${scene.caption_text}`
            : ''}
        </p>
      </div>

      <audio ref={audioRef} src={audioUrl ?? undefined} onEnded={handleEnded} preload="auto" />

      <ol className="grid grid-cols-2 gap-2 md:grid-cols-4">
        {scenes.map((item, index) => (
          <li key={item.scene_id}>
            <button
              type="button"
              aria-current={index === current ? 'true' : undefined}
              onClick={() => {
                goTo(index);
                setPlaying(true);
              }}
              className="w-full rounded-md border border-border p-2 text-left aria-[current=true]:border-accent"
            >
              <span className="block text-xs text-muted">
                {`${t('storyboard.scene')} ${String(item.position + 1)}`}
              </span>
              <span className="block truncate text-sm">{item.caption_text}</span>
            </button>
          </li>
        ))}
      </ol>

      {scene?.attribution ? (
        <p className="text-xs text-muted">
          {t('storyboard.credit')}: {scene.attribution.author} ({scene.attribution.provider}) ·{' '}
          <a href={scene.attribution.page_url} target="_blank" rel="noreferrer">
            {scene.attribution.license}
          </a>
        </p>
      ) : null}
    </div>
  );
}
