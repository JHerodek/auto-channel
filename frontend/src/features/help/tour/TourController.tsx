// Dispara o tour: sozinho na primeira vez (enquanto `tour_completed_at` estiver vazio) e
// sob pedido (Ajuda › Refazer tour). Concluir ou pular grava a data em /me.
import { useEffect, useRef } from 'react';

import { api } from '@/api/client';

import { startTour, TOUR_START_EVENT } from './tour';

const ME_PATH = '/api/v1/me';
const FIRST_RUN_DELAY_MS = 800;

export function TourController() {
  const me = api.useQuery('get', ME_PATH, {}, { retry: false });
  const { mutate: saveMe } = api.useMutation('patch', ME_PATH);
  const autoStarted = useRef(false);

  useEffect(() => {
    const launch = () => {
      startTour(() => {
        saveMe({ body: { tour_completed_at: new Date().toISOString() } });
      });
    };
    const onRequest = () => {
      launch();
    };
    window.addEventListener(TOUR_START_EVENT, onRequest);
    return () => {
      window.removeEventListener(TOUR_START_EVENT, onRequest);
    };
  }, [saveMe]);

  useEffect(() => {
    if (!me.data || autoStarted.current || me.data.tour_completed_at) return;
    autoStarted.current = true;
    // Espera a tela montar antes de apontar para os alvos.
    const timer = window.setTimeout(() => {
      startTour(() => {
        saveMe({ body: { tour_completed_at: new Date().toISOString() } });
      });
    }, FIRST_RUN_DELAY_MS);
    return () => {
      window.clearTimeout(timer);
    };
  }, [me.data, saveMe]);

  return null;
}
