---
paths:
  - "backend/**"
  - "frontend/**"
  - "desktop/**"
---

# Testes

- **Cobertura mínima: 80%** (backend: `uv run pytest --cov=autochannel --cov-fail-under=80`; frontend e desktop: threshold no Vitest).
- **Locais:** `backend/tests/{unit,integration,e2e}/` espelhando `src/autochannel/`; frontend em `*.test.tsx` ao lado do componente; desktop em `desktop/src/**/*.test.ts`; E2E em `frontend/e2e/` (Playwright).
- **Proibido chamar APIs reais ou pagas** (Gemini, YouTube, TikTok, Meta, X, ElevenLabs, Pexels):
  - unitários usam os `Fake…` dos adaptadores;
  - contratos de adaptador usam cassetes gravados (`pytest-recording`/VCR) **sem segredos** (filtrar headers e query params);
  - um teste que precise de rede real deve ser marcado `@pytest.mark.live` e fica fora da suíte padrão.
- **Banco:** os testes de integração usam **SQLite em arquivo temporário com WAL** (igual ao produto), nunca `:memory:`. A fila tem testes de reserva concorrente (várias tarefas asyncio) e de lease expirado; o rate limiter tem testes com relógio congelado.
- **Render:** o compilador de timeline tem *golden tests* (comando/filter graph esperado). O render real usa clipes de 1–3 s dos fixtures e **o FFmpeg do `ffmpeg.lock`**. Há teste de concatenação sem desvio (duração de vídeo = áudio mestre ±1 quadro).
- **Segurança local:** testes de Host inválido, Origin estranho, requisição sem token e SSE de outra origem.
- **Máquina de estados:** teste para toda transição válida e para as inválidas principais.
- **UI:** Testing Library (comportamento, não implementação); fluxos críticos no Playwright nos temas claro e escuro.
- Testes determinísticos: relógio congelado (`time-machine`/`vi.useFakeTimers`), seeds fixos e nada dependente da ordem de execução.
- Bug corrigido = teste que falhava antes da correção.
