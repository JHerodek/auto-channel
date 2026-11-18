// Tour de primeiro uso (F1-T32): passos, abertura e fim. Usa driver.js (MIT).
import { driver } from 'driver.js';
import 'driver.js/dist/driver.css';

import { t } from '@/lib/i18n';

/** Evento para abrir o tour (Ajuda › Refazer tour). */
export const TOUR_START_EVENT = 'ac:tour-start';

interface TourStepDef {
  selector: string;
  title: string;
  description: string;
}

/** Passos do tour, na ordem da tela. Passos cujo alvo não está na tela são pulados. */
export const TOUR_STEPS: readonly TourStepDef[] = [
  {
    selector: '[data-tour="sidebar"]',
    title: t('tour.sidebar.title'),
    description: t('tour.sidebar.body'),
  },
  {
    selector: '[data-tour="project"]',
    title: t('tour.project.title'),
    description: t('tour.project.body'),
  },
  {
    selector: '[data-tour="nav-pipeline"]',
    title: t('tour.pipeline.title'),
    description: t('tour.pipeline.body'),
  },
  {
    selector: '[data-tour="nav-ideas"]',
    title: t('tour.ideas.title'),
    description: t('tour.ideas.body'),
  },
  {
    selector: '[data-tour="help"]',
    title: t('tour.help.title'),
    description: t('tour.help.body'),
  },
];

/** Abre o tour nos passos cujos alvos existem. `onFinished` roda ao sair, por qualquer caminho. */
export function startTour(onFinished: () => void): boolean {
  const steps = TOUR_STEPS.filter((step) => document.querySelector(step.selector) !== null).map(
    (step) => ({
      element: step.selector,
      popover: { title: step.title, description: step.description },
    }),
  );
  if (steps.length === 0) return false;

  // Movimento reduzido: sem animação de transição do balão.
  const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const previous = document.activeElement instanceof HTMLElement ? document.activeElement : null;
  const instance = driver({
    steps,
    animate: !reduceMotion,
    allowClose: true,
    showProgress: true,
    nextBtnText: t('tour.next'),
    prevBtnText: t('tour.prev'),
    doneBtnText: t('tour.done'),
    onDestroyed: () => {
      // O foco volta para onde estava antes do tour (teclado não se perde).
      previous?.focus();
      onFinished();
    },
  });
  instance.drive();
  return true;
}
