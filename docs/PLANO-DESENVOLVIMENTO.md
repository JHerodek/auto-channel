# Plano de desenvolvimento: Auto-Channel

> Versão 2.1, 17/11/2026. Adaptada para execução por modelos pequenos (Haiku): cada tarefa de F0 a F6 ganhou uma **ficha passo a passo** em `docs/plano/`. Os IDs não mudaram.
> Referências: `docs/ARQUITETURA.md` (decisões em §9, ADR-001 a ADR-018), `docs/UI-UX.md`, `docs/FRONTEND.md`, `docs/MODELO-DADOS.md`.
> **Como usar:** pegue a primeira tarefa `- [ ]` cujas dependências estejam todas `- [x]`, priorizando P0 > P1 > P2 e, no empate, a menor estimativa. Abra a **ficha** dela (§0) e siga os passos. Ao concluir (DoD na §8), marque `- [x]`. Comando: `/next-task`.
> **Dependências** sempre com o ID completo (ex.: `F0-T17a`). **Estimativas** em dias de trabalho focado (`0,5d`, `1d`); nenhuma tarefa passa de 1 dia. Recalibre após a F0. As datas ficam `[PREENCHER]`, já que não há prazo fixo.

## 0. Execução com o Haiku: fichas, passos e regras

Este arquivo é o **índice** (o quê, em que ordem, dependências). O **como** vive em `docs/plano/`:

- [docs/plano/README.md](plano/README.md): regras de ouro, comandos de qualidade (gates), convenções, quando parar e perguntar, modelo de relatório.
- Fichas da F1: [IA e roteiro](plano/F1-1-ia-e-roteiro.md) (T01–T07), [voz e mídia](plano/F1-2-voz-e-midia.md) (T08–T14), [render](plano/F1-3-render.md) (T15–T20), [publicação e UI](plano/F1-4-publicacao-e-ui.md) (T21–T32).
- Fichas da F0: [parte 1](plano/F0-1-base.md) (T01–T12), [parte 2](plano/F0-2-fila-e-ui.md) (T13a–T21), [parte 3](plano/F0-3-login-manual-externa.md) (T22–T27).
- **F2 a F6 têm ficha**, escritas de uma vez a partir dos nomes **planejados** (sem o código das fases anteriores). Ao abrir cada fase, rode `/detail-phase <fase>` em modo **revisão** (ver o comando) para conferir os nomes reais antes de executar.

Princípios da adaptação:

1. **Passo** = no máximo ~30 min, até 3 arquivos novos e **uma verificação objetiva** (comando + saída esperada). Tarefa = 3 a 7 passos.
2. **Cada passo traz o teste junto** e termina com o resultado real do comando, nunca "deve passar".
3. **Exemplos concretos** (valores, JSON, tabelas de casos) em vez de descrições abstratas; os blocos de código são esboços que o executor confere no Context7 antes de usar.
4. **Escopo fechado e pontos de parada** explícitos: o executor não decide arquitetura, não troca dependência, não faz commit/push.
5. **Tarefas com ação humana** (Etapa final: F0-T22 a F0-T24, F1-T30, F2-T16, F4-T09, F5-T03, F5-T08, F5-T09, F5-T23 e F5-T26; push e PR da F0-T06) estão marcadas na ficha como "Ação do usuário". Na Fase 5, a lista completa do que depende de você está em "Ações do usuário na Fase 5", dentro da Etapa final.
6. O cálculo de tempo das fichas é por passo; some os passos para recalibrar a estimativa da tarefa após a F0.

## 1. Objetivo e escopo

**Objetivo:** entregar a **plataforma completa** do Auto-Channel. É um app desktop (Electron) de custo zero, para um único usuário, que automatiza a produção e a distribuição de vídeos para vários canais faceless, com revisão humana e bom funcionamento em hardware modesto.

**Dentro do escopo:**
- Multi-projetos com configurações em camadas e credenciais criptografadas.
- Pipeline completo: ideação → roteiro (Gemini + fallback) → guardrails → TTS + alinhamento + legendas → B-roll/imagens → storyboard → áudio mestre → render 16:9 e 9:16 → thumbnails → SEO → conformidade → aprovação → agendamento → publicação ou exportação.
- Estúdio com edição por cena e **editor de timeline** (aparar, dividir, mover, textos, transições, áudio).
- Vídeo por IA opcional: ComfyUI local (gratuito) e Veo (pago).
- App desktop Electron com instalador por usuário, reparo, desinstalação e atualização automática.
- Comentários, analytics e insights, estratégia de SEO e monetização, **painel de receita**.
- **Manual do usuário dentro do app** (ajuda contextual, busca offline, tour).
- **Login opcional** (desligado por padrão) e **botão Sair**.
- Publicação em YouTube/Shorts, TikTok, Instagram Reels, Facebook e X (X condicionado ao spike F5-T08).
- Fase opcional de nuvem (F6).

**Fora do escopo:**
- Multiusuário e papéis no desktop (ADR-012). O login é opcional e de um único usuário; papéis só se a F6 expuser painel online com várias pessoas.
- PostgreSQL em qualquer fase (ADR-002). O SQL é portável, mas nenhuma tarefa implementa backend Postgres.
- Instalação "para todos os usuários" do Windows (ADR-011).
- Geração de vídeo por IA **ativada por padrão**. Outros provedores (Runway etc.) só por novos adaptadores.
- Instalar o ComfyUI ou baixar modelos automaticamente.
- Instaladores para macOS e Linux.
- Qualquer recurso de engajamento artificial.
- App mobile.

## 2. Premissas e restrições

| Item | Valor |
|---|---|
| Equipe | 1 pessoa (solo) |
| Prazo | Sem prazo fixo; estimativas por tarefa (§5) |
| Orçamento | **Zero**: Gemini free tier, Edge-TTS/Piper, faster-whisper, Pexels/Pixabay, YouTube API, GitHub (CI, Pages, Releases) |
| **Exceções ao orçamento zero** | Só se ativadas pelo usuário: **Veo** (pago por segundo; desligado por padrão, com teto mensal e freio) e **F6/AWS** (gratuita só durante o Free Tier; depois, custo mensal baixo, ver ARQUITETURA §2.4) |
| Hardware | **Limitado**: perfil 720p, `veryfast`, 1 slot, encoder de hardware quando houver |
| Stack | Python 3.12/FastAPI, **SQLite WAL**, React/Vite/TS, Electron, FFmpeg fixado (`ffmpeg.lock`) |
| Ferramentas | uv, pnpm, Docker Compose (dev), Ruff, mypy, ESLint, Prettier, pytest, Vitest, Playwright |
| Dependências externas | Auditoria da YouTube API, app review TikTok/Meta, Edge-TTS não oficial, limites do Gemini free tier, tier gratuito do X |

## 3. Arquitetura e decisões técnicas

```mermaid
flowchart LR
  subgraph Desktop["App Electron (PC do usuário)"]
    UI["SPA React"] -- token por instância --> P["Processo único<br/>API + worker + agendador + render"]
    P --> DB[("SQLite WAL")]
    P --> FS[("storage local")]
    P --> FF["FFmpeg (ffmpeg.lock)"]
  end
  P --> GEM["Gemini / fallback"]
  P --> TTS["Edge-TTS / Piper + faster-whisper"]
  P --> STK["Pexels / Pixabay"]
  P --> YT["YouTube API"]
  P --> SOC["TikTok · Meta · X"]
  P -. opcional .-> CUI["ComfyUI (GPU)"]
  P -. opcional .-> VEO["Veo (pago)"]
  subgraph Cloud["F6 opcional"]
    LMB["Lambda render (fora de VPC)"]
    EC2["EC2 micro: painel 24/7"]
  end
  P -. offload .-> LMB
```

Decisões (ARQUITETURA §9): SQLite padrão (ADR-002), fila com token bucket (ADR-003), render com áudio mestre e segmentos normalizados (ADR-004), desktop por usuário com reparo via `--repair` (ADR-011), usuário único e API local protegida (ADR-012), OAuth loopback e relay HTTPS (ADR-013), upload direto (ADR-014), FFmpeg GPL fixado (ADR-015) e alinhamento forçado (ADR-016).

## 4. Fases e marcos

| Fase | Objetivo | Critérios de aceite | Estimativa |
|---|---|---|---|
| **F0, Fundação** | Esqueleto executável, seguro e com CI | `docker compose --profile local up -d` sobe `app` e `frontend`; a API recusa Host e Origin estranhos e requisição sem token; projeto criado; job de teste respeita o rate limit e aparece na UI via SSE; CI verde com o FFmpeg fixado | ~23d |
| **F1, MVP YouTube** | Primeiro vídeo produzido pelo sistema | Um vídeo do canal NutriçãoMente vai de ideia a **enviado pela API** com conformidade mínima. Se a auditoria já foi aprovada, fica **agendado com `publishAt`**; senão, fica privado e a produção é **exportada** para publicação manual. A duração de áudio e vídeo bate (±1 quadro) | ~31,5d |
| **F2, App desktop** | Instalação completa, custo zero | O instalador `.exe` funciona num Windows limpo sem admin; F1 roda inteira no app; reparar recupera arquivos e banco sem perder dados; desinstalar mantém ou remove os dados com backup; reinstalar sobre dados mantidos dispensa o onboarding | ~17,5d |
| **F3, Produção avançada** | Qualidade e controle editorial | Re-render só do segmento e das junções afetadas; um vídeo editado na timeline renderiza igual à prévia; Short publicado; comentário respondido com aprovação; vídeo por IA gerado (ComfyUI ou Veo) dentro do teto | ~30d |
| **F4, Inteligência** | Decisões guiadas por dados | Insight aplicado ao prompt muda o roteiro; heatmap de horários com dados reais; estágio do YPP calculado; painel de receita mostra entradas por fonte (API do YouTube se o spike confirmar, CSV do Studio e lançamentos manuais) e a margem frente aos custos | ~13,5d |
| **F5, Omnichannel** | Distribuição em várias redes | Um vídeo publicado em ≥3 plataformas por upload direto a partir da matriz de distribuição | ~10,5d |
| **F6, Nuvem (opcional)** | Render reserva e operação 24/7 | Render por Lambda dentro do *always free*; painel 24/7 publica no TikTok com o PC desligado; IaC sem RDS e sem NAT | ~10,5d |
| **Etapa final, trilha externa** | Publicar o site e usar contas reais | Site no ar; consentimento e auditoria da YouTube enviados; spikes de OAuth (TikTok, Meta, X) e de receita feitos; assinatura de código pedida | ~5d |

## 5. Backlog por fase

Formato: `ID · descrição · prioridade · estimativa · dependências · arquivos/módulos`.

### F0: Fundação

Fichas passo a passo: [parte 1](plano/F0-1-base.md) (T01–T12), [parte 2](plano/F0-2-fila-e-ui.md) (T13a–T21), [parte 3](plano/F0-3-login-manual-externa.md) (T22–T27).

- [x] **F0-T01** · Inicializar git, monorepo (`backend/`, `frontend/`, `desktop/`, `infra/`), `.env.example` · P0 · 0,5d · — · raiz
- [x] **F0-T02** · `ffmpeg.lock` (versão, URL e SHA-256 por SO de um build GPL fixo) + script `scripts/fetch-ffmpeg` usado por Docker, CI e desktop + `THIRD_PARTY_NOTICES.md` com a licença GPL do FFmpeg e a oferta de fonte (ADR-015) · P0 · 0,5d · F0-T01 · `ffmpeg.lock`, `scripts/`, `THIRD_PARTY_NOTICES.md`
- [x] **F0-T03** · Backend: `pyproject.toml` com uv, Ruff, mypy estrito, pytest-cov (80%), app FastAPI com `/healthz` · P0 · 0,5d · F0-T01 · `backend/`
- [x] **F0-T04** · Frontend: Vite + React + TS strict, Tailwind, shadcn/ui, ESLint + Prettier, Vitest · P0 · 0,5d · F0-T01 · `frontend/`
- [x] **F0-T05** · Docker Compose de dev, perfil `local`: `app` (processo único, FFmpeg via `fetch-ffmpeg`) + `frontend`; volume `./data` · P0 · 0,5d · F0-T02, F0-T03, F0-T04 · `docker-compose.yml`, `infra/docker/`
- [x] **F0-T06** · CI (GitHub Actions): lint, typecheck e testes de backend e frontend; `scripts/check_docs.py`; instala o FFmpeg do `ffmpeg.lock` (com cache); SQLite em arquivo temporário; job `desktop` adicionado na F2-T01 · P0 · 1d · F0-T02, F0-T03, F0-T04 · `.github/workflows/ci.yml`
- [x] **F0-T07** · SQLAlchemy async + aiosqlite (WAL, `busy_timeout`, `foreign_keys`), tipos portáveis, Alembic em modo batch, migração inicial (`users` com linha única, `projects`) · P0 · 1d · F0-T03 · `autochannel/db/`, `migrations/`
- [x] **F0-T08** · Convenções da API: `/api/v1`, RFC 9457, paginação por cursor, OpenAPI · P0 · 1d · F0-T03 · `autochannel/api/`
- [x] **F0-T09** · Segurança da API local (ADR-012): bind `127.0.0.1`, token por instância (cookie `HttpOnly; SameSite=Strict`; no dev, impresso no log), allowlist de Host, validação de Origin, sem CORS, cabeçalhos de segurança, testes de ataque (rebinding, CSRF) · P0 · 1d · F0-T08 · `autochannel/api/security.py`
- [x] **F0-T10** · CRUD de Projetos + isolamento por `project_id`; arquivar/restaurar e exclusão física com confirmação e exportação sem credenciais (UI-UX §6.1) · P0 · 1d · F0-T07, F0-T09 · `autochannel/api/projects/`, `domain/`
- [x] **F0-T11** · Módulo `secrets`: AES-256-GCM em envelope, KEK por provedor (env no dev; `safeStorage` na F2-T05), `credentials`, `last4` · P0 · 1d · F0-T07 · `autochannel/secrets/`
- [x] **F0-T12** · Settings em camadas: tabela `settings`, schema Pydantic por namespace **com os escopos aceitos declarados**, resolução sistema → global → projeto → produção · P0 · 1d · F0-T10 · `autochannel/settings/`
- [x] **F0-T13a** · Fila: tabela `jobs`, enfileirar na transação, reserva atômica (`BEGIN IMMEDIATE` + `UPDATE … RETURNING`), lease e ceifador · P0 · 1d · F0-T07 · `autochannel/jobs/`
- [x] **F0-T13b** · Retries com backoff e jitter, `dead`, `job_events`, política por tipo · P0 · 0,5d · F0-T13a · `autochannel/jobs/`
- [x] **F0-T14** · Rate limiter: token bucket por `rate_key` (rpm, tpm, rpd, concurrency), `rate_buckets` persistido para RPD, job sem ficha recebe `run_after` sem consumir tentativa, backoff adaptativo em 429 · P0 · 1d · F0-T13a · `autochannel/jobs/ratelimit.py`
- [x] **F0-T15** · Runtime do worker + agendador no mesmo processo da API (lifespan), capacidades, desligamento gracioso · P0 · 1d · F0-T13b, F0-T14 · `autochannel/jobs/worker.py`, `scheduler/`
- [x] **F0-T16** · `EventBus` em memória + SSE (com validação de Origin e token) · P1 · 0,5d · F0-T09, F0-T15 · `autochannel/api/events.py`
- [x] **F0-T17a** · Shell da UI: layout, sidebar, seletor de projeto, tema claro/escuro/sistema, cliente da API gerado do OpenAPI (`openapi-typescript` + `openapi-fetch` + `openapi-react-query`), `GET/PATCH /api/v1/me` para salvar o tema · P0 · 1d · F0-T04, F0-T07, F0-T08, F0-T09 · `frontend/src/app/`, `frontend/src/api/`
- [x] **F0-T17b** · Onboarding (sem login): chave do Gemini, TTS padrão, primeiro projeto · P0 · 1d · F0-T17a, F0-T10, F0-T11 · `frontend/src/features/onboarding/`
- [x] **F0-T18a** · Configurações globais: telas por namespace e campos secretos (`••••last4`, Substituir, Testar) · P0 · 1d · F0-T11, F0-T12, F0-T17a · `frontend/src/features/settings/`
- [x] **F0-T18b** · Configurações do projeto: herança/sobrescrita por campo · P0 · 1d · F0-T18a · `frontend/src/features/settings/`
- [x] **F0-T19** · Tela da Fila: jobs, retries, falhas, buckets de rate limit, coluna e filtro de **capacidade** (`required_capability`) e **backend** (`inline`/`agent`/`lambda`) · P1 · 1d · F0-T16, F0-T17a · `frontend/src/features/queue/`
- [x] **F0-T20** · `usage_records` + `budgets` (teto por projeto e por provedor; gasto calculado de `usage_records`) com freio automático · P1 · 1d · F0-T10, F0-T13a · `autochannel/usage/`
- [x] **F0-T21** · `audit_logs` (configurações, credenciais, transições) · P1 · 0,5d · F0-T07, F0-T10 · `autochannel/audit/`

**Login opcional, Sair e manual**

- [x] **F0-T25** · Login opcional no backend (ADR-012): campos em `users` (`login_enabled` padrão `false`), tabela `sessions`, middleware que só exige sessão se o login estiver ligado, argon2id, espera progressiva após erros, código de recuperação, comando `autochannel reset-login`; testes com login ligado e desligado · P1 · 1d · F0-T07, F0-T09 · `autochannel/api/auth/`, `autochannel/cli.py`
- [x] **F0-T26** · UI: botão `⏻` Sair (**Encerrar sessão** com login ligado; **Sair do Auto-Channel** chama `POST /api/v1/system/shutdown`, que finaliza jobs com segurança), tela `/login` condicional, Configurações › Segurança (ligar/desligar, senha, bloqueio por inatividade, novo código) · P1 · 1d · F0-T25, F0-T18a · `frontend/src/features/auth/`, `frontend/src/features/settings/security/`
- [x] **F0-T27** · Infra do manual (ADR-018): `docs/manual/` com front matter por capítulo, rota `/help` (Markdown, sumário, busca offline com índice gerado no build), painel contextual `?`/`F1` por rota; `check_docs.py` passa a verificar se cada rota do sitemap tem capítulo · P1 · 1d · F0-T17a · `docs/manual/`, `frontend/src/features/help/`, `scripts/check_docs.py`

### F1: MVP YouTube

Fichas passo a passo: [IA e roteiro](plano/F1-1-ia-e-roteiro.md) (T01–T07), [voz e mídia](plano/F1-2-voz-e-midia.md) (T08–T14), [render](plano/F1-3-render.md) (T15–T20), [publicação e UI](plano/F1-4-publicacao-e-ui.md) (T21–T32).

- [x] **F1-T01** · Porta `LLMProvider` + adaptador Gemini (saída estruturada) + `FakeLLMProvider`; chamadas via rate limiter, **com os limites reais (rpm, rpd) lidos das Configurações**: hoje `jobs/ratelimit.py::LIMITS` só é preenchido pela rota de demonstração do perfil dev, então fora dele nada é limitado · P0 · 1d · F0-T12, F0-T14 · `providers/llm/`
- [x] **F1-T02** · Fallback compatível com OpenAI com troca automática · P0 · 0,5d · F1-T01 · `providers/llm/`
- [x] **F1-T03** · `prompt_templates` versionados + seeds (ideação, roteiro, SEO, thumbnail) · P0 · 1d · F1-T01 · `providers/llm/prompts/`
- [x] **F1-T04** · `series`, `ideas`, `productions` + máquina de estados com testes de transição; arquivar/restaurar e exclusão física só de arquivadas (UI-UX §6.1) · P0 · 1d · F0-T13b · `domain/production.py`
- [x] **F1-T05** · Job `ideation.generate` + tela Ideias · P0 · 1d · F1-T03, F1-T04, F0-T16, F0-T17a · `pipeline/ideation.py`, `frontend/src/features/ideas/`
- [x] **F1-T06** · `scripts` + `scenes` + `script.generate` · P0 · 1d · F1-T05 · `pipeline/script.py`
- [x] **F1-T07** · Guardrails por nicho com relatório e bloqueio · P0 · 1d · F1-T06 · `pipeline/guardrails.py`
- [x] **F1-T08** · Porta `TTSProvider` + Edge-TTS (timings nativos) + Piper (sem timings; voz baixada sob demanda); áudio **por cena** · P0 · 1d · F1-T06 · `providers/tts/`
- [x] **F1-T09** · Porta `AlignmentProvider` + **faster-whisper** (modelo pequeno, CPU int8, download sob demanda, casamento com o texto do roteiro) gerando `word_timings` para qualquer TTS (ADR-016) · P0 · 1d · F1-T08 · `providers/align/`
- [x] **F1-T10** · `voice_profiles` + jobs `voice.synthesize` e `voice.align` + `voiceovers` · P0 · 1d · F1-T08, F1-T09, F1-T11 · `pipeline/voice.py`
- [x] **F1-T11** · Porta `StorageBackend` (local) + `assets` com dedupe por SHA-256 · P0 · 1d · F0-T07 · `storage/`
- [x] **F1-T12** · Perfil de render: resolução, fps, preset, encoder (com fallback para `libx264`) e **parâmetros de normalização** de segmento (ADR-004) · P0 · 0,5d · F0-T02 · `render/profile.py`
- [x] **F1-T13** · Porta `StockMediaProvider` + Pexels: variante na resolução do perfil, recorte do trecho usado (*mezzanine*), atribuição; job `assets.resolve` · P0 · 1d · F1-T06, F1-T11, F1-T12 · `providers/stock/`
- [x] **F1-T14** · **Storyboard**: pôster por cena + legenda + narração sincronizada no navegador; trocar clipe sem render; portão opcional · P1 · 1d · F1-T10, F1-T13, F0-T17a · `frontend/src/features/production/storyboard/`
- [x] **F1-T15** · Spec da Timeline JSON + `timeline.build` (16:9) com grade de quadros cumulativa · P0 · 1d · F1-T10, F1-T13 · `render/timeline.py`, `docs/referencia-tecnica/timeline-render.md`
- [x] **F1-T16** · `audio.master`: concat da narração + trilha com ducking + `loudnorm`; mede as fronteiras reais das cenas · P0 · 1d · F1-T10, F1-T12 · `render/audio_master.py`
- [x] **F1-T17a** · Compilador de segmento só de vídeo: quadros exatos, Ken Burns/fit, normalização rígida · P0 · 1d · F1-T12, F1-T15, F1-T16 · `render/ffmpeg/`
- [x] **F1-T17b** · Golden tests do compilador + teste de concatenação de 15 segmentos sem desvio (ffprobe) · P0 · 1d · F1-T17a · `backend/tests/render/`
- [x] **F1-T18** · Legendas ASS por segmento (chunker quebra na fronteira da cena; cues locais entram no hash) · P0 · 1d · F1-T09, F1-T17a · `render/captions.py`
- [x] **F1-T19** · `render.assemble`: concat `-c copy` + mux do áudio mestre + checagem de duração (±1 quadro) · P0 · 0,5d · F1-T17b, F1-T18 · `render/assemble.py`
- [x] **F1-T20** · `brand_kits` + templates de thumbnail (Pillow) + 3 variantes · P1 · 1d · F1-T11 · `render/thumbnails/`
- [x] **F1-T21** · `seo_metadata` + `seo.generate` (YouTube) · P0 · 0,5d · F1-T06 · `pipeline/seo.py`
- [x] **F1-T22** · **Conformidade mínima** antes do primeiro upload: `containsSyntheticMedia`, disclaimer, atribuições de stock na descrição, `madeForKids`; bloqueia a aprovação se faltar algo · P0 · 1d · F1-T13, F1-T21 · `domain/compliance.py`
- [x] **F1-T23** · OAuth YouTube (ADR-013): callback loopback na rota da API, PKCE, **escopos `youtube.upload` + `youtube.force-ssl` + `yt-analytics.readonly` + `yt-analytics-monetary.readonly`** (este último já na 1ª conexão, para o painel de receita da F4 não exigir reconsentimento; inofensivo em canal fora do YPP), cliente por projeto opcional, `social_accounts`; o cliente OAuth real do Google (F0-T22) só entra na Etapa final, até lá use fake · P0 · 1d · F0-T11 · `publishers/youtube/auth.py`
- [x] **F1-T24a** · Publisher YouTube: upload resumable, `publishAt`, `thumbnails.set`, `containsSyntheticMedia` · P0 · 1d · F1-T19, F1-T20, F1-T22, F1-T23 · `publishers/youtube/`
- [x] **F1-T24b** · **QuotaMeter genérico** (`publishers/quota.py`) com as regras do YouTube; bloqueio e reagendamento quando a cota acaba · P0 · 0,5d · F1-T24a · `publishers/quota.py`
- [x] **F1-T25** · Exportar produção (MP4 + thumbnail + metadados `.txt`) para publicação manual; estado `EXPORTED` · P0 · 0,5d · F1-T19, F1-T20, F1-T21 · `pipeline/export.py`
- [x] **F1-T26a** · `approvals` + Estúdio: abas Roteiro, Narração e player · P0 · 1d · F1-T19, F0-T17a · `frontend/src/features/production/`
- [x] **F1-T26b** · Estúdio: abas SEO, Thumbnails, Conformidade e aprovação final · P0 · 1d · F1-T26a, F1-T20, F1-T22 · `frontend/src/features/production/`
- [x] **F1-T27** · Esteira Kanban básica (colunas por estado, progresso via SSE, ações rápidas) · P0 · 1d · F1-T04, F0-T16, F0-T17a · `frontend/src/features/pipeline/`
- [x] **F1-T28** · Gestão de disco: retenção por estado (ARQUITETURA §4.7), job `storage.cleanup`, cota com alerta, tela de uso e **Limpar cache de mídia** · P1 · 1d · F1-T11, F1-T19 · `storage/retention.py`, `frontend/src/features/settings/storage/`
- [x] **F1-T29** · E2E do caminho feliz com fakes (ideia → enviado/exportado) · P0 · 1d · F1-T24b, F1-T25, F1-T26b, F1-T27 · `frontend/e2e/`, `backend/tests/e2e/`
- [x] **F1-T31** · Manual, capítulos do MVP: Primeiros passos, Projetos e configurações, Produção (roteiro, voz, storyboard), Publicação no YouTube (incl. auditoria e exportação manual), Solução de problemas, Glossário; com capturas · P1 · 1d · F0-T27, F1-T29 · `docs/manual/`
- [x] **F1-T32** · Tour de primeiro uso + checklist "Primeiro vídeo" na Visão Geral · P2 · 1d · F0-T27, F1-T27 · `frontend/src/features/help/tour/`

### F2: App desktop (Electron)

Fichas passo a passo: [Electron e backend](plano/F2-1-electron-e-backend.md) (T01–T09), [instalador e reparo](plano/F2-2-instalador-e-reparo.md) (T10a–T18).

- [x] **F2-T01** · Projeto Electron + TS em `desktop/` (`contextIsolation`, sem `nodeIntegration`); ESLint, Prettier, `typecheck`, Vitest; job `desktop` no CI · P0 · 1d · F1-T29 · `desktop/`, `.github/workflows/ci.yml`
- [x] **F2-T02** · Empacotar o backend (PyInstaller) como processo único com entrypoints `serve` e `--repair` (o reparo é real desde a F2-T11: `autochannel --repair` executa `run_repair`) · P0 · 1d · F2-T01 · `backend/packaging/`
- [x] **F2-T03** · Embutir o FFmpeg do `ffmpeg.lock` + `THIRD_PARTY_NOTICES` no pacote + detecção de encoders de hardware · P0 · 0,5d · F2-T02, F0-T02 · `desktop/resources/`
- [x] **F2-T04** · Supervisor: porta aleatória em `127.0.0.1`, token por instância como cookie na sessão, health check, reinício, logs com rotação · P0 · 1d · F2-T02, F0-T09 · `desktop/src/main/supervisor.ts`
- [x] **F2-T05** · KEK no `safeStorage` (DPAPI do usuário) · P0 · 0,5d · F2-T04, F0-T11 · `desktop/src/main/secrets.ts`
- [x] **F2-T06** · Bandeja, auto-início, notificações nativas; **Sair do Auto-Channel** (menu `⏻` e bandeja) encerra o sidecar e a bandeja, perguntando antes se há render ou upload em andamento; fechar no `X` só minimiza (configurável) · P1 · 1d · F2-T04 · `desktop/src/main/tray.ts`
- [x] **F2-T07** · Primeira execução: benchmark, escolha do perfil de render e detecção de GPU/VRAM · P1 · 1d · F2-T03, F2-T04 · `desktop/`, `frontend/src/features/onboarding/`
- [x] **F2-T08** · Backup e restauração: API de backup online do SQLite + storage + configurações num `.zip` · P0 · 1d · F2-T04 · `autochannel/backup/`, `frontend/src/features/settings/backup/`. Passo 5 (fluxo no desktop, depende de `runTool` da F2-T07) e passo 7 (fechamento com revisão do `security-auditor`) ficam na Etapa final
- [x] **F2-T09** · electron-builder (NSIS, **por usuário**, `oneClick: false`, licença Apache 2.0, pasta, pt-BR) + electron-updater via GitHub Releases · P0 · 1d · F2-T04 · `desktop/electron-builder.yml`, `.github/workflows/release.yml`
- [x] **F2-T10a** · NSIS customizado: detectar instalação existente e mostrar página de manutenção (**Reparar / Desinstalar**) · P0 · 1d · F2-T09 · `desktop/build/installer.nsh`
- [x] **F2-T10b** · "Modificar" em Aplicativos instalados apontando para a manutenção + parâmetros silenciosos (`/S`, `/repair`, `/uninstall`, `/keepdata`) · P1 · 1d · F2-T10a · `desktop/build/installer.nsh`
- [x] **F2-T11** · `--repair`: `PRAGMA integrity_check`, checkpoint do WAL, migrações, locks e PIDs órfãos, atalhos, auto-início, caches; log em `logs/repair-*.log`; **nunca toca dados**. Acionado pelo instalador depois de reinstalar os arquivos · P0 · 1d · F2-T02, F2-T10a · `autochannel/repair/`
- [x] **F2-T12** · Diagnóstico e reparo no app (Configurações › Sobre) + pacote de diagnóstico sem segredos · P1 · 1d · F2-T11 · `frontend/src/features/settings/about/`
- [x] **F2-T13a** · Desinstalar: parar processos, checkpoint, escolher entre **manter dados** (padrão) e **remover tudo** · P0 · 1d · F2-T10a · `desktop/build/installer.nsh`
- [x] **F2-T13b** · "Remover tudo": backup antes (F2-T08), aviso sobre credenciais, limpeza de registro, atalhos e `%APPDATA%` · P0 · 1d · F2-T13a, F2-T08 · `desktop/build/installer.nsh`
- [x] **F2-T14** · Reinstalar sobre dados mantidos: detectar `%APPDATA%/Auto-Channel`, migrar e reconectar sem onboarding · P1 · 0,5d · F2-T13a · `desktop/src/main/`
- [x] **F2-T15** · Componentes no app: atalho, auto-início e vozes Piper (**só com licença compatível com uso comercial**, licença exibida antes do download) · P1 · 1d · F2-T06, F1-T08 · `frontend/src/features/settings/system/`
- [ ] **F2-T18** · Manual: instalação, atualização, reparo, desinstalação, backup e segurança (login opcional, `--reset-login`) · P1 · 0,5d · F2-T17, F0-T27 · `docs/manual/`

### F3: Produção avançada

Fichas passo a passo: [render incremental](plano/F3-1-render-incremental.md) (T01–T10), [editor de timeline](plano/F3-2-editor-de-timeline.md) (T11a–T21), [vídeo por IA](plano/F3-3-video-por-ia.md) (T22–T28).

- [x] **F3-T01** · Roteiro de Short derivado + timeline 9:16 (crop inteligente ou fundo desfocado) · P0 · 1d · F1-T15 · `pipeline/script.py`, `render/`
- [x] **F3-T02** · Cache por `segment_hash` independente de posição + re-render só do que mudou · P0 · 1d · F1-T19 · `render/`
- [x] **F3-T03** · Aba Cenas: trocar termo, escolher resultado, upload de clipe, travar cena · P0 · 1d · F3-T02, F1-T26a · `frontend/src/features/production/scenes/`
- [x] **F3-T04** · Versões, comparação e aba Histórico · P1 · 1d · F3-T02 · `frontend/…/history/`
- [x] **F3-T05** · Kanban completo: arrastar com validação, visão Lista, ações em massa, teclado · P1 · 1d · F1-T27 · `frontend/src/features/pipeline/`
- [x] **F3-T06** · Calendário editorial · P1 · 1d · F1-T24a · `frontend/src/features/calendar/`
- [x] **F3-T07a** · Comentários: varredura agendada + classificação de risco · P0 · 1d · F1-T24a · `pipeline/engagement.py`
- [x] **F3-T07b** · Comentários: rascunho por IA, aprovação e envio + tela · P0 · 1d · F3-T07a · `frontend/src/features/engagement/`
- [x] **F3-T08** · Séries e playlists · P2 · 0,5d · F1-T24a · `publishers/youtube/playlists.py`
- [x] **F3-T09** · Imagem por IA + Pixabay · P2 · 1d · F1-T13 · `providers/image/`, `providers/stock/`
- [x] **F3-T10** · Conformidade completa: licenças de trilha, originalidade/YPP, afiliados (evolui F1-T22) · P1 · 1d · F1-T22 · `domain/compliance.py`

**Editor de timeline**

- [x] **F3-T11a** · `timeline_drafts` + API de operações validadas (`trim`, `split`, `move`, `delete`, `add_text`, `set_transition`, `set_volume`) · P0 · 1d · F3-T02 · `domain/timeline_ops.py`, `api/timeline.py`
- [x] **F3-T11b** · Desfazer/refazer no servidor + versões por autosave · P0 · 1d · F3-T11a · `domain/timeline_ops.py`
- [x] **F3-T12** · Compilador: textos sobrepostos (ASS/`drawtext`, presets do brand kit) · P0 · 1d · F3-T11a · `render/ffmpeg/`
- [x] **F3-T13** · Compilador: **segmentos de junção** com `xfade`, invalidando só as junções vizinhas, com golden tests · P0 · 1d · F3-T11a · `render/ffmpeg/transitions.py`
- [x] **F3-T14** · Proxies 360p, miniaturas e forma de onda · P1 · 1d · F3-T02 · `render/proxies.py`
- [x] **F3-T15a** · UI: timeline multitrilha (régua, zoom, trilhas) · P0 · 1d · F3-T11a, F3-T14 · `frontend/src/features/editor/`
- [x] **F3-T15b** · UI: playhead sincronizado ao player + snap · P0 · 1d · F3-T15a · `frontend/src/features/editor/`
- [x] **F3-T16a** · UI: aparar e dividir · P0 · 1d · F3-T15b, F3-T11b · `frontend/src/features/editor/`
- [x] **F3-T16b** · UI: mover, excluir (*ripple*), atalhos, desfazer/refazer · P0 · 1d · F3-T16a · `frontend/src/features/editor/`
- [x] **F3-T17** · UI: textos com presets e prévia sobre o player · P1 · 1d · F3-T12, F3-T15b · `frontend/src/features/editor/text/`
- [x] **F3-T18** · UI: transições com presets · P1 · 1d · F3-T13, F3-T15b · `frontend/src/features/editor/transitions/`
- [x] **F3-T19** · Áudio: volume por trilha e clipe, fades, ducking editável (refaz o áudio mestre) · P2 · 1d · F3-T15b, F1-T16 · `render/audio_master.py`, `frontend/src/features/editor/audio/`
- [x] **F3-T20** · *Rebase* das edições ao regenerar roteiro ou narração, com conflitos por cena · P1 · 1d · F3-T11b, F3-T03 · `domain/timeline_rebase.py`
- [x] **F3-T21** · "Renderizar trecho" (prévia fiel) + E2E do editor · P0 · 1d · F3-T16b, F3-T17, F3-T18 · `frontend/e2e/`

**Vídeo por IA (opcional; desligado por padrão)**

- [x] **F3-T22** · Porta `VideoGenProvider` + fake + job `assets.generate_video` (operação longa, cache por prompt, download, registro) · P1 · 1d · F1-T13, F0-T20 · `providers/video/`
- [x] **F3-T23** · Adaptador **Veo**: namespace `video_gen` (só global e projeto), modelo livre, resolução, duração, áudio, preço/s editável, limites, custo estimado, `usage_records` · P1 · 1d · F3-T22 · `providers/video/veo.py`
- [ ] **F3-T24** · Adaptador **ComfyUI**: URL, workflows versionados (Wan 2.2 5B, LTX-Video), timeout e cancelamento · P1 · 1d · F3-T22 · `providers/video/comfyui.py` _(movida para a Etapa final: depende da documentação externa do ComfyUI)_
- [x] **F3-T25** · Origem do visual por cena + botão "Gerar com IA" (custo e confirmação) + marcação de conteúdo sintético · P1 · 1d · F3-T23, F3-T03, F1-T22 · `frontend/src/features/production/scenes/`
- [x] **F3-T26** · Teste de conexão do ComfyUI com GPU/VRAM detectada no desktop · P2 · 0,5d · F3-T24, F2-T07 · `frontend/src/features/settings/`
- [x] **F3-T27** · Regra automática por tipo de cena (ComfyUI → Veo → stock) respeitando o orçamento · P2 · 0,5d · F3-T25, F3-T24 · `pipeline/assets.py`
- [x] **F3-T28** · Manual: cenas, editor de timeline (atalhos), vídeo por IA (ComfyUI e Veo, custos), comentários · P1 · 0,5d · F3-T21, F3-T25, F0-T27 · `docs/manual/`

### F4: Inteligência

Fichas passo a passo: [analytics e insights](plano/F4-1-analytics-e-insights.md) (T01–T08), [receita](plano/F4-2-receita.md) (T09–T14), [fechamento](plano/F4-3-fechamento.md) (T15–T21).

**O que falta fazer na F4:**

- [x] **F4-T04** (palavras-chave): código concluído e gates rodados.
- [x] F4-T11 a F4-T14.
- [x] `publications`: data real de publicação (`published_at`, migração `2417148b3f1a`) como âncora da coleta; sem data, a publicação não é coletada e o motivo vai em `skipped.no_published_at`.
- [x] Disparar a geração de insights automaticamente após o snapshot d7 (`insights.generate`, chave `sha256(insights:publicação:d7)`, na mesma transação do snapshot).
- [x] Trocar o upsert de snapshots por um upsert atômico (há corrida teórica).
- [x] Revisar com `platform-compliance` (F4-T01, F4-T10) e `ui-reviewer` (telas). A revisão foi feita e os achados corrigíveis já estão corrigidos (commits 46231ff, 120a830, 751bb6b, ded89d9). O que depende de conferência online (política de dados, reconexão com conta real) está na Etapa final, em "Ações do usuário na Fase 4".
- [x] Revisar ou reverter as alterações em `pipeline/engagement.py` e `publishers/youtube/comments.py`, que estão fora do escopo da F4.
- [x] Achar e corrigir o teste que trava na suíte de integração do backend. Resolvido: não havia travamento; o ambiente não tinha o FFmpeg fixado (`scripts/fetch-ffmpeg`), o que gerava 65 falhas e 3 erros. Com o FFmpeg instalado, a suíte completa roda em cerca de 10 minutos.
- [x] Escrever o manual (F4-T14) e remover os `TODO(F4-T14)` do código.
- [x] Validação independente da F4 (8 revisões: código, segurança, conformidade e UI) e correções P0, P1 e P2 (PRs #96, #98 e #100); fechamento nas tarefas F4-T15 a F4-T20 (ficha F4-3). O que continua do usuário está em "Ações do usuário na Fase 4"; a F4-T21 (menu lateral, Configurações da receita e edição de lançamentos) também foi concluída.

As ações que dependem de você na F4 (spike de receita, limites do YPP e cota do Analytics) estão na Etapa final, em "Ações do usuário na Fase 4".

- [x] **F4-T01** · Coleta do YouTube Analytics (D+1/D+7/D+28) · P0 · 1d · F1-T24a, F1-T23 · `publishers/youtube/analytics.py`
- [x] **F4-T02a** · Tela Analytics: cards, série temporal, tabela · P0 · 1d · F4-T01 · `frontend/src/features/analytics/`
- [x] **F4-T02b** · Curva de retenção com marcadores de cena · P1 · 1d · F4-T02a · `frontend/src/features/analytics/`
- [x] **F4-T03** · Insights de retenção + "aplicar ao prompt" · P1 · 1d · F4-T01, F1-T03 · `pipeline/insights.py`
- [x] **F4-T04** · Palavras-chave e tendências · P1 · 1d · F1-T01 · `pipeline/strategy/keywords.py`
- [x] **F4-T05** · Heatmap de horários + sugestão de agendamento · P1 · 1d · F4-T01 · `pipeline/strategy/posting_times.py`
- [x] **F4-T06** · Ganchos e CTAs com desempenho · P2 · 1d · F4-T01 · `pipeline/strategy/hooks.py`
- [x] **F4-T07** · Monetização: estágio frente ao YPP (inscritos e horas do analytics), plano, links de afiliado · P1 · 1d · F4-T01, F1-T21 · `pipeline/strategy/monetization.py`
- [x] **F4-T08** · Visão Geral global (projetos, custos, cotas, disco, alertas) · P1 · 1d · F0-T20, F4-T01, F1-T28 · `frontend/src/features/overview/`

**Painel de receita (monetização)**

- [x] **F4-T10** · Tabela `revenue_entries` + coletor diário da API (por dia e por vídeo, D-3 a D-0 regravados porque a receita é estimada e revisada), via rate limiter; 403/fora do YPP vira estado "não monetizado", sem erro; a hipótese da API é validada pelo spike F4-T09 na Etapa final (até lá, fake; o painel já funciona com CSV e lançamentos manuais) · P1 · 1d · F1-T23, F4-T01 · `publishers/youtube/revenue.py`, migração
- [x] **F4-T11** · Importação do CSV exportado do YouTube Studio (Analytics › Receita) como fonte alternativa ou complementar, com deduplicação por dia/vídeo · P1 · 1d · F4-T10 · `pipeline/revenue_import.py`
- [x] **F4-T12** · Lançamentos manuais e de afiliados/patrocínios/produtos (valor, data, fonte, link de `monetization_links`, vídeo opcional) + conversão de moeda com taxa informada pelo usuário · P1 · 1d · F4-T10, F4-T07 · `api/revenue.py`
- [x] **F4-T13** · **Painel de Receita** do projeto: cards (receita do mês, RPM, CPM, receita/vídeo), série temporal por fonte, receita × custo (`usage_records`) = margem, tabela por vídeo; visão consolidada na Visão Geral · P1 · 1d · F4-T10, F4-T12, F4-T08 · `frontend/src/features/revenue/`
- [x] **F4-T14** · Manual: analytics, estratégia e **receita** (fontes, importação do CSV do Studio, lançamentos, estimativas) · P1 · 0,5d · F4-T13, F0-T27 · `docs/manual/`

**Fechamento da validação (F4-T15 a F4-T21):** ficha em [F4-3](plano/F4-3-fechamento.md). Origem: as revisões independentes da Fase 4; o que é do usuário continua em "Ações do usuário na Fase 4".

- [x] **F4-T15** · Verificação completa com FFmpeg fixado (backend, frontend, e2e), e2e da importação do CSV e das abas da Estratégia, e diagnóstico do CI (jobs falham em ~2 s sem log) · P0 · 1d · F4-T14, F2-T09 · `frontend/e2e/f4-receita-estrategia.spec.ts`
- [x] **F4-T16** · Editar link de afiliado e ações nos estados vazios de Insights e Palavras-chave · P2 · 0,5d · F4-T14 · `frontend/src/features/strategy/`
- [x] **F4-T17** · Heatmap sem contar a mesma produção duas vezes, `rate_key` do Analytics e fuso do projeto na receita · P1 · 0,5d · F4-T14 · `api/strategy/router.py`, `pipeline/revenue.py`
- [x] **F4-T18** · Gasto do mês em decimal na Visão Geral e título do vídeo na curva de retenção · P1 · 0,5d · F4-T14 · `api/overview/router.py`, `frontend/src/features/analytics/`
- [x] **F4-T19** · Painel de Receita na moeda de exibição (USD ou BRL) e taxa padrão pré-preenchida no lançamento · P1 · 1d · F4-T14 · `frontend/src/features/revenue/`
- [x] **F4-T20** · Fechamento da Fase 4: conferir "Ações do usuário", atualizar plano e manual e entregar o relatório final · P0 · 0,5d · F4-T15, F4-T16, F4-T17, F4-T18, F4-T19 · `docs/PLANO-DESENVOLVIMENTO.md`
- [x] **F4-T21** · Acabamentos de navegação e configuração: itens de menu lateral para Analytics, Estratégia e Receita, página de Configurações da receita (moeda de exibição e taxa) e editar ou apagar lançamento manual · P2 · 1,5d · F4-T19 · `frontend/src/app/`, `frontend/src/features/revenue/`

### F5: Omnichannel

Fichas passo a passo: [publishers](plano/F5-1-publishers.md) (T01–T07), [cota, UI e guias](plano/F5-2-quota-ui-e-guias.md) (T08–T13), [correções da revisão de 25/11/2026](plano/F5-3-correcoes-da-revisao.md) (T14–T33).

> **F5-T23 e F5-T26 estão na Etapa final** (dependem de acessar a documentação e as contas das redes). A ficha de cada uma continua em [F5-3](plano/F5-3-correcoes-da-revisao.md).

- [x] **F5-T01** · Porta `Publisher` generalizada + matriz de distribuição + `publications` por plataforma · P0 · 1d · F1-T24b · `publishers/base.py`
- [x] **F5-T02** · SEO por plataforma · P0 · 1d · F5-T01 · `pipeline/seo.py`
- [x] **F5-T04** · Publisher TikTok: **`FILE_UPLOAD` em partes**; aviso de `SELF_ONLY` sem auditoria; as regras de redirect são validadas no spike F5-T03 (Etapa final), até lá com fake · P1 · 1d · F5-T01, F3-T01 · `publishers/tiktok/`
- [x] **F5-T05** · Publisher Instagram Reels: **upload resumable** (`rupload`); validar o tipo de login exigido; as regras de redirect são validadas no spike F5-T03 (Etapa final), até lá com fake · P1 · 1d · F5-T01, F3-T01 · `publishers/instagram/`
- [x] **F5-T06** · Fallback de URL pública temporária: túnel efêmero de um único arquivo, token aleatório, encerra após o download ou em 15 min · P2 · 1d · F5-T05 · `publishers/temp_url.py`
- [x] **F5-T07** · Publisher Facebook (Página: upload resumable, agendamento nativo); as regras de redirect são validadas no spike F5-T03 (Etapa final), até lá com fake · P2 · 1d · F5-T01 · `publishers/facebook/`
- [x] **F5-T10** · QuotaMeter: regras por plataforma + reagendamento automático (**generaliza a F1-T24b**, sem duplicar) · P0 · 1d · F5-T01, F1-T24b · `publishers/quota.py`
- [x] **F5-T11** · Tela Publicações · P1 · 1d · F5-T01 · `frontend/src/features/distribution/`
- [x] **F5-T12** · Guia de conexão por plataforma · P1 · 1d · F5-T04, F5-T05 · `docs/guias/conectar-plataformas.md`
- [x] **F5-T13** · Manual: conectar e publicar em cada plataforma (resume o guia técnico F5-T12 em linguagem de usuário) · P1 · 0,5d · F5-T12, F0-T27 · `docs/manual/`
- [x] **F5-T14** · Correção P0: ligar Instagram e Facebook ao pipeline (registro, fábrica de contexto por conta, `FORMAT` por plataforma) · P0 · 1d · F5-T05, F5-T07 · `pipeline/publish.py`, `publishers/registry.py`
- [x] **F5-T15** · Correção P0: `rate_key` em todo `publish.upload` + job `publish.poll` que chama `status()` · P0 · 1d · F5-T10, F5-T14 · `pipeline/publish_poll.py`
- [x] **F5-T16** · Correção P0: rótulo de conteúdo gerado por IA e legendas completas (aviso, atribuição, hashtags) nas redes sem YouTube · P0 · 1d · F5-T02, F5-T14 · `pipeline/seo.py`
- [x] **F5-T17** · Correção P0: `redirect_uri` e porta do relay OAuth usam a porta efetiva do servidor (desktop) · P0 · 0,5d · F5-T03 · `server.py`, `api/main.py`
- [x] **F5-T18** · Falha permanente marca `failed` (sem estado preso) e reserva de cota idempotente · P1 · 0,5d · F5-T10 · `pipeline/publish.py`
- [x] **F5-T19** · Estado da Produção no fluxo multi-rede via `ProductionStateMachine` · P1 · 0,5d · F5-T14 · `domain/production.py`
- [x] **F5-T20** · Idempotência e retomada dos publishers (Instagram, Facebook, TikTok) e envio por stream · P1 · 1d · F5-T14, F5-T15 · `publishers/`
- [x] **F5-T21** · Endurecimento de segurança: `temp_url`, callback YouTube, `repr` de segredos, PKCE da Meta e ADR-013 · P1 · 0,5d · F5-T17 · `publishers/temp_url.py`, `api/oauth/`
- [x] **F5-T22** · Cota e banco: instante de uso próprio, lock curto, regra de janela única, escopo por projeto · P2 · 1d · F5-T18 · `publishers/quota.py`
- [x] **F5-T24** · Ajustes da tela Publicações (paginação, estados, toasts, foco, chaves) · P2 · 0,5d · F5-T11 · `frontend/src/features/distribution/`
- [x] **F5-T25** · Docs e manual: cancelamento, passo a passo por rede, guia e ADR · P1 · 0,5d · F5-T13 · `docs/manual/`
- [x] **F5-T27** · Rotas de início do OAuth de TikTok, Instagram e Facebook (`start`, fluxos de troca do `code`, cofre e `social_accounts`, desconexão), com serviços simulados; a conexão real é da Etapa final · P1 · 1,5d · F5-T03, F5-T04, F5-T05, F5-T07 · `api/oauth/`, `publishers/*/flow.py`
- [x] **F5-T28** · Soltar o lock de escrita do SQLite no refresh de token (YouTube, TikTok, Meta) · P2 · 1d · F5-T22 · `publishers/*/tokens.py`
- [x] **F5-T29** · Tela: conectar e desconectar TikTok, Instagram e Facebook em Contas conectadas · P1 · 1d · F5-T27 · `frontend/src/features/`
- [x] **F5-T30** · `status` e `platform` como valores fechados (enum) na API e na tela Publicações · P2 · 0,5d · F5-T24 · `domain/distribution.py`, `frontend/src/features/distribution/`
- [x] **F5-T31** · "Tentar de novo" reabre a produção já publicada (`reopen_distribution`) · P2 · 0,5d · F5-T19 · `pipeline/distribution_state.py`
- [x] **F5-T32** · Unificar o código duplicado de Instagram e Facebook (`publishers/meta/common.py`) e validar ids só com dígitos ASCII · P2 · 0,5d · F5-T20 · `publishers/meta/common.py`
- [x] **F5-T33** · Escolher a Página do Facebook no app depois do consentimento, em vez de conectar todas · P2 · 1d · F5-T27, F5-T29 · `publishers/meta/flow.py`, `api/oauth/`, `frontend/src/features/publishing/`

### F6: Nuvem (opcional; exceção ao orçamento zero após o Free Tier)

Fichas passo a passo: [agente, storage e Lambda](plano/F6-1-agente-storage-lambda.md) (T01a–T03b), [infra e custos](plano/F6-2-infra-e-custos.md) (T04a–T06).

- [x] **F6-T01a** · Protocolo do Render Agent: lease (long-poll) e heartbeat · P1 · 1d · F3-T02 · `agent/`, `api/agents.py`
- [x] **F6-T01b** · `complete`/`fail` assinados, URLs pré-assinadas, tela de agentes · P1 · 1,5d · F6-T01a, F6-T02 · `agent/`, `frontend/src/features/queue/`
- [x] **F6-T02** · `S3Storage` (área de troca `render/`, porta `TransferStore`) com lifecycle · P1 · 1d · F1-T11 · `storage/s3.py`
- [x] **F6-T03a** · Imagem Lambda (FFmpeg do `ffmpeg.lock`) com handler por segmento, **sem acesso ao banco** · P1 · 1d · F6-T02, F1-T17b · `infra/lambda-render/`
- [x] **F6-T03b** · Disparo assíncrono, callback HMAC, teto mensal de GB-s · P1 · 1d · F6-T03a, F6-T01b · `render/backends/lambda.py`
- [x] **F6-T04a** · OpenTofu: EC2 micro (`standard`) + EBS + S3 + IAM mínimo; **sem RDS, sem NAT, sem KMS CMK** · P2 · 1d · F6-T02 · `infra/aws/` (`tofu validate` verde; pendente só a revisão do security-auditor/devops)
- [x] **F6-T04b** · OpenTofu: Lambda **sem `vpc_config`** + ECR + Litestream para backup do SQLite no S3 · P2 · 1d · F6-T04a, F6-T03a · `infra/aws/` (`tofu validate` verde; pendente só a revisão do security-auditor/devops)
- [x] **F6-T05** · Perfil `hybrid`: Caddy/HTTPS, **login com senha** (argon2id) no painel online, app desktop como agente · P2 · 1d · F6-T04a, F6-T01b · `infra/`, `autochannel/api/auth/` (`caddy validate` verde na imagem caddy:2; `shellcheck -S warning` sem erros; pendente só a revisão do security-auditor/devops)
- [x] **F6-T06** · Documentar custos após o Free Tier e o desligamento seguro da F6 · P2 · 0,5d · F6-T04b · `docs/guias/implantacao-aws.md`

### Etapa final: trilha externa (contas reais)

Tudo aqui exige conta, console ou serviço real do usuário (Google Cloud, GitHub Pages, formulários, redes sociais, canal no YPP, assinatura de código). Por isso fica **por último**: o primeiro uso é local e o código de todas as fases anteriores é testado com fakes. Os IDs não mudaram e a ficha de cada tarefa continua na fase de origem.

- As tarefas de código que dependiam destas passam a depender só do código. Elas usam fakes (nunca chamar API real em teste) e a confirmação real acontece nesta etapa.
- Ordem sugerida: F0-T23, F0-T22, F0-T24, F1-T30, F5-T03, F5-T08, F5-T09, F5-T26, F5-T23, F4-T09, F2-T16, F3-T24.
- Sem esta etapa o sistema roda inteiro no computador local. No YouTube, a produção fica privada ou é exportada para publicação manual (F1-T25) até a auditoria ser aprovada.
- Estimativa da etapa: ~5d, mais o tempo de espera de terceiros (aprovação da auditoria, elegibilidade de assinatura).

- [x] **F3-T24** · Adaptador **ComfyUI** (movida da F3): URL, workflows versionados (`wan22_5b_t2v@v1`, `ltx_video_t2v@v1`), timeout e cancelamento, com testes de API e de grafo. **Fechada sem geração real:** o ComfyUI foi testado em CPU, mas a máquina de desenvolvimento tem 7,8 GB de RAM e só GPU Intel integrada; o checkpoint completo (~10 GB) e o fp8 (~5 GB) não carregam. Pendências para a máquina com GPU NVIDIA: gerar os dois workflows de ponta a ponta, confirmar o comprimento de frames do LTX (8n+1; `frames_for` ainda produz 4n+1) e trocar o nome do checkpoint do LTX se o arquivo oficial divergir · P1 · 1d · F3-T22
- [x] **F0-T23** · Site estático gratuito (GitHub Pages): descrição do app, **política de privacidade**, termos de uso e página de relay OAuth reservada (ADR-013) · P0 · 1d · F0-T01 · `site/`
- [ ] **F0-T22** · Google Cloud: projeto, YouTube Data API v3 + YouTube Analytics API, cliente OAuth "Desktop app", tela de consentimento **"Em produção"** (evita a expiração de refresh token em 7 dias do modo Teste) · P0 · 0,5d · — · `docs/guias/conectar-plataformas.md`
- [ ] **F0-T24** · **Enviar o formulário de auditoria da YouTube API** com descrição de uso, escopos, links do site e capturas de tela/mockups · P0 · 0,5d · F0-T22, F0-T23 · `docs/guias/conectar-plataformas.md`
- [ ] **F1-T30** · Auditoria YouTube: gravar screencast do fluxo real e responder ao Google · P1 · 0,5d · F1-T24a, F0-T24 · `docs/guias/conectar-plataformas.md`
- [ ] **F5-T03** · Spike OAuth (ADR-013): relay HTTPS estático (F0-T23) para o loopback, `state` com porta, PKCE; validar as regras de redirect de TikTok, Meta e X · P0 · 1d · F0-T23, F1-T23 · `site/oauth/`, `docs/adr/0013-*.md` · código dos passos 1 a 3 pronto; passos 4 e 5 são ações do usuário (ver "Ações do usuário na Fase 5")
- [ ] **F5-T08** · **Spike X**: verificar o tier gratuito atual e a permissão de upload de mídia; registrar a decisão · P1 · 0,5d · F5-T03 · `docs/guias/conectar-plataformas.md` · o roteiro já está escrito; as respostas e a decisão são ações do usuário (ver "Ações do usuário na Fase 5")
- [ ] **F5-T09** · Publisher X (**só se a F5-T08 aprovar**; senão, adaptador desativado e documentado); depende da decisão do F5-T08 (ação do usuário); até lá, o adaptador segue desativado · P2 · 1d · F5-T01 · `publishers/x/`
- [ ] **F5-T26** · Verificação oficial de limites, escopos, versão da Graph API e campos de divulgação de IA das redes (exige liberar os domínios das plataformas na rede da sessão) · P1 · 0,5d · F5-T16, F5-T23 · `docs/guias/conectar-plataformas.md` · ação do usuário
- [ ] **F5-T23** · TikTok: `creator_info`, privacidade por publicação e `audited` na API · P2 · 0,5d · F5-T26, F5-T15 · `publishers/tiktok/` · só depois de confirmar os campos oficiais do `creator_info` (F5-T26, exige acesso à documentação da rede); os três passos da ficha saem juntos
- [ ] **F4-T09** · **Spike de receita do YouTube**: com um canal do YPP, verificar se `reports.query` com `yt-analytics-monetary.readonly` devolve `estimatedRevenue`, `estimatedAdRevenue`, `estimatedRedPartnerRevenue`, `grossRevenue`, `cpm`, `playbackBasedCpm`, `monetizedPlaybacks` e `adImpressions` em relatório de **canal** (a doc do Google é contraditória); registrar a decisão em ADR. Sem canal no YPP, a tarefa fica bloqueada e o painel usa só CSV/manual · P1 · 0,5d · F0-T22, F1-T23, F4-T01 · `docs/adr/0017-receita-youtube.md` — bloqueada: sem canal no YPP (ação do usuário)
- [ ] **F2-T17** · Teste de fumaça em VM limpa: instalar, atualizar, reparar (arquivo apagado, banco travado), desinstalar mantendo e removendo, reinstalar sobre dados · P0 · 1d · F2-T10b, F2-T11, F2-T13b, F2-T14, F2-T15 · `docs/guias/instalacao-desktop.md`
- [ ] **F2-T16** · Assinatura de código: pedir assinatura gratuita para open source (ex.: SignPath Foundation, verificar elegibilidade); publicar SHA-256 de cada instalador · P2 · 0,5d · F2-T09 · `.github/workflows/release.yml`

#### Ações do usuário na Fase 4

O que depende de você para fechar a Fase 4. O código está pronto com fakes; a confirmação real só pode ser feita por você.

- **Spike de receita do YouTube (F4-T09):** com um canal no YPP, rodar `backend/scripts/spike_revenue.py` e colar no chat só a tabela de status HTTP e nomes de colunas (sem valores em dinheiro). Com o resultado, registrar a decisão no ADR-017. Sem canal no YPP, a tarefa continua bloqueada e o painel segue com CSV e lançamentos manuais.
- **Limites do YPP (F4-T07):** conferir na página oficial do Programa de Parcerias do YouTube os limites de inscritos, horas de exibição e Shorts. Confira também se existe um **nível antecipado** (menos inscritos e horas, com recursos parciais) e os requisitos extras (uploads públicos em 90 dias, verificação em duas etapas, país elegível). Registrar a data e o link em `docs/conformidade/politicas-plataformas.md`, ajustar `YppThresholds` (e modelar o nível antecipado, se existir) e trocar `YPP_VERIFIED_ON` (hoje "pendente") pela data da conferência. A sessão de desenvolvimento não acessa `support.google.com`.
- **Cota do YouTube Analytics:** confirmar no console do Google Cloud o limite diário da API de Analytics (hoje 10.000/dia, provisório) e registrar a data de verificação em `publishers/quota.py` (o `rate_key` do Analytics já é por conta social; confirmar se a cota vale por cliente OAuth ou por projeto do Google Cloud e ajustar se for o caso).
- **Reconexão com conta real (escopo de receita):** com uma conta do YouTube, conectar, ativar a receita (escopo `yt-analytics-monetary.readonly`) e confirmar que o refresh token anterior não invalida o grant novo. Registrar o resultado no guia de conexão. Depende da autorização incremental da F4 (ded89d9).
- **Política de dados da API (prazos de retenção):** conferir o texto vigente da política de dados de usuário dos YouTube API Services, sobretudo os prazos de armazenamento de dados de Analytics e de receita, e ajustar a exclusão ao desconectar (ded89d9) e o manual se o prazo exigir. O código já apaga os dados da API ao desconectar e quando a conta é revogada. Falta decidir, com o texto vigente, se é preciso um **job de expiração** (a política costuma exigir atualizar ou apagar dados autorizados com mais de 30 dias e apagar em até 7 dias após a revogação). Se for, abrir tarefa para ele. A revisão de compliance feita nesta sessão não teve acesso online.
- **Moeda do canal e métricas de anúncio (CPM, impressões de anúncio):** depois do spike F4-T09, com canal no YPP, decidir a moeda real do canal (hoje USD fixo) e se `cpm` e `adImpressions` entram no painel de receita (hoje "sem dados"). O coletor já envia `currency=USD` explicitamente; confirme na documentação do `reports.query` que a moeda do relatório é essa e remova o `TODO(F4-T09)` de `publishers/youtube/revenue.py`. A moeda de **exibição** do painel (BRL) e a taxa padrão já existem como configurações do namespace `revenue` no backend; ligá-las ao painel é a F4-T19. O que continua sendo seu é confirmar a moeda **real** do canal.
- **CI do GitHub (jobs falham em ~2 s, sem log):** desde cerca de 14:24 UTC de 25/11/2026 os 4 jobs do `CI` (backend, frontend, docs, desktop) falham em 2 a 4 segundos, sem log (o download devolve 404), na `main` e em todos os PRs; a última execução verde foi a 231 (13:39 UTC). Os mesmos gates passam localmente: backend 2418 testes com cobertura de 86,27%, frontend 825 testes, e2e 16 testes e `check_docs.py`. Parece ser de infraestrutura (runner, faturamento ou cota do Actions): abra a aba Actions e as configurações da conta e reexecute um PR quando voltar ao normal. A sessão de desenvolvimento não vê o log.
- **Escopos OAuth do YouTube:** hoje a primeira conexão pede upload, `youtube.force-ssl` e `yt-analytics.readonly`. Decidir se vale pedir `force-ssl` e o Analytics só ao ativar comentários, playlists e coleta (autorização incremental, como já é feito para a receita), e conferir o que o formulário de verificação do app OAuth exige para cada escopo sensível ou restrito. Registrar a justificativa de cada escopo em `docs/conformidade/politicas-plataformas.md`.
- **Divulgação de afiliado e promoção paga:** conferir as regras do YouTube sobre promoção paga (e o campo correspondente em `videos.insert`), as diretrizes da FTC e as do CONAR. O código já exige o aviso na descrição quando há link de afiliado. Decidir se o aviso também deve ser falado ou em tela no vídeo (principalmente em Shorts) e se o app preenche o campo de promoção paga da API. Com a decisão, abrir tarefa.
- **Decisões de produto da F4:**
  - publicações `private_unaudited` não recebem `published_at` nem analytics; decidir se há promoção automática quando o vídeo virar público;
  - CSV do Studio sem coluna de ID de vídeo e com várias linhas na mesma data hoje dá erro explicativo; decidir se deve somar por data;
  - a linha "Total" é ignorada em qualquer coluna, o que descarta um vídeo cujo título seja literalmente "Total"; decidir se isso é aceitável;
  - links de afiliado agora exigem `https://` (URLs `http://` dão 422); confirmar que isso é o desejado.

#### Ações do usuário na Fase 5

O que depende de você para fechar a Fase 5. Cada item diz em qual passo da ficha entra. O código dessas tarefas já está pronto com fakes; o que falta é a confirmação real, que só você pode fazer. Nada disto deve ser feito pelo executor sem o seu pedido.

- **Consoles de TikTok, Meta e X (F5-T03, passo 1):** registrar os apps e informar se cada console aceita o `redirect_uri` HTTPS do relay (`https://<usuário>.github.io/…/oauth/<rede>/`). Depende do site no ar (F0-T23).
- **Matriz de redirect (F5-T03, passo 4):** preencher a tabela de `docs/adr/0013-oauth-relay.md` com Sim, Não ou Incerto, a data e o link da página oficial de cada resposta. "Incerto" é uma resposta válida e vira pergunta ao executor.
- **Decisão por plataforma (F5-T03, passo 5):** relay ou plano B (dispositivo, código colado no app, ou adiar a rede). Se alguma rede ficar sem caminho, o executor para e volta a você antes de seguir.
- **Spike do X (F5-T08, passo 2):** responder as cinco perguntas do roteiro em `docs/guias/conectar-plataformas.md` (seção "X (Twitter): spike"), cada resposta com data e link.
- **Teste manual do X (F5-T08, passo 3, opcional):** um `initialize` de mídia com a sua conta, sem publicar nada. Registrar o código HTTP e o texto do erro, sem tokens.
- **Decisão sobre o X (F5-T08, passo 4):** implementar (com a autenticação e o custo aceitos) ou não. Se implementar, a F5-T09 segue nos passos 1 a 4; se não, só o passo 5 (adaptador desativado e documentado).
- **Tipo de login do Instagram (F5-T05, passo 1):** com uma conta Business ou Creator ligada a uma Página e um app Meta, criar um contêiner `upload_type=resumable` para cada tipo de login e registrar qual funcionou. O resultado define o padrão do `login_type`.
- **Auditoria do TikTok (F5-T04 e F5-T12):** solicitar a auditoria do app no TikTok for Developers. Até aprovada, todo post sai `SELF_ONLY` e a tela avisa.
- **Página do Facebook e app Meta (F5-T07, passos 1 e 2):** criar a Página e confirmar, na documentação oficial, os endpoints de Reels e as permissões. Se a Meta exigir revisão do app para publicar com contas que não são de testador, essa revisão é sua.
- **Túnel para URL pública temporária (F5-T06, passos 1 e 3):** escolher o túnel (por exemplo `cloudflared`) e aceitar instalá-lo. Sem essa escolha, o fallback fica desligado.
- **Publicação real de teste:** só com um pedido explícito seu, na sua conta. Nenhuma publicação real é feita durante o desenvolvimento.
- **Decisões registradas (adiadas para a auditoria do TikTok):** conferir na documentação oficial do Direct Post o `creator_info`, o consentimento do usuário e o rótulo de conteúdo gerado por IA (`is_aigc`); ver se é exigido antes de solicitar a auditoria. Até lá, o publicador envia `SELF_ONLY` e não há escolha de privacidade. O host de upload do TikTok continua validado só pelo sufixo `tiktokapis.com`, sem lista exata; fechar a lista quando o host oficial for confirmado.
- **X e relay OAuth (F5-T03 passos 4 e 5, F5-T08):** mandados para a Etapa final, como você decidiu.
- **Privacidade dos posts no TikTok (F5-T04):** hoje todo post sai `SELF_ONLY`, mesmo após a auditoria. Decidir, depois da aprovação da auditoria, se o app passa a permitir escolher a privacidade por publicação (depende do `creator_info`, ver acima).
- **Números e endpoints marcados como SPIKE nos guias e publishers (F5-T04, T05, T07, T09, T10):** confirmar na documentação oficial e registrar a data e o link. Inclui o limite de 15 publicações por dia no TikTok, 25 em 24 h no Instagram, 10 por dia na Página do Facebook, a versão v21.0 da Graph API, os escopos de Facebook e Instagram, os 60 dias de validade do token, a janela de agendamento do Facebook e os limites de duração e tamanho. Lista em `docs/guias/conectar-plataformas.md`.
- **Códigos de erro da Meta (F5-T05 e T07):** confirmar o significado dos códigos 190, 10, 200, 4, 17, 32 e 613 na documentação; hoje o código 200 é traduzido como "revisão do app", o que pode ser mais amplo que isso.
- **Auditoria do X e preço por uso (F5-T08):** conferir o plano gratuito e o custo por post e por upload na página oficial de preços, antes da decisão.
- **Liberar o acesso à documentação das redes (F5-T26):** a sessão do agente não abre `developers.tiktok.com`, `developers.facebook.com` e `docs.x.com`. Libere esses três domínios na rede da sessão (ou confira você mesmo as páginas) para fechar a verificação oficial: cotas por rede (TikTok 15/dia e 6 requisições por minuto no `init`, Instagram 25 em 24 h, Facebook 10/dia), limites de duração, tamanho e legenda, versão vigente da Graph API (hoje `v21.0`), escopos mínimos (inclui `pages_read_engagement` do Facebook), formato do `code_challenge` do TikTok, proporção vertical obrigatória no TikTok, e se a Meta aceita PKCE.
- **Campos de divulgação de conteúdo gerado por IA (F5-T26):** confirmar o campo nativo do TikTok e o rótulo da Meta. Hoje o aviso vai só como texto no fim da legenda (F5-T16).
- **Política de engajamento da Meta (F5-T26):** o prompt do Instagram pede "uma pergunta para comentários"; conferir se isso é aceitável.
- **Respostas das redes que o código assume (F5-T26):** o `media_id` do Instagram quando a resposta de `media_publish` se perde; o efeito de repetir o `finish` do Reel do Facebook; o campo do link na resposta de status do TikTok.
- **TikTok: `creator_info` e privacidade (F5-T23):** depois da T26, implementar `creator_info`, a escolha de privacidade por publicação (coluna `privacy`, campo no agendamento, schema gerado) e o `audited` na API, juntos.

**Passos reais embutidos em tarefas de código.** Não têm ID próprio: a tarefa continua na fase de origem, fecha só com fakes (`MockTransport`, `FakeTunnelProvider`, `FakeLambdaClient`, `tofu validate`) e o passo real roda aqui, depois do uso local. Cada um está marcado como "Etapa final" na ficha.

| Passo real | Ficha | O que fica pendente até aqui |
|---|---|---|
| Spike do tipo de login do Instagram (Facebook Login for Business × Business Login for Instagram), com conta e app Meta | F5-T05, passo 1 | O adaptador recebe `login_type` explícito, sem padrão assumido; o guia registra "Resultado do spike: pendente" |
| Escolha e adaptador real do túnel (`cloudflared` ou outro) | F5-T06, passos 1 e 3 | Só a porta, o `FakeTunnelProvider` e o servidor de um arquivo; fallback desligado |
| Revogação real do refresh token no Google (`POST https://oauth2.googleapis.com/revoke`) ao reconectar **e ao desconectar** o YouTube (`POST …/oauth/youtube/actions/disconnect`, botão no Estúdio) | F1-T23 | Revogação atrás da porta `TokenRevoker`, validada com fake e `MockTransport`; a chamada real só roda com o cliente OAuth real (F0-T22). Sem rede ou sem revogar, a desconexão local conclui e a resposta traz `remote_revoked: false` |
| Reservas de IA reais (OVHcloud AI Endpoints anônimo e Kilo Gateway): **já confirmado na documentação oficial (18/11/2026)**: URL base do OVH, 2 req/min por IP e modelo no anônimo, `gpt-oss-120b` com `json_schema` e function calling no catálogo, Kilo anônimo só para modelos `:free` (200 req/h por IP) em `https://ai-gateway.kilo.ai/api/v1`. **Mitigado no código:** o adaptador tenta `json_schema` estrito (com `additionalProperties: false` e todos os campos em `required`), desce para `json_schema` sem `strict` e depois para `json_object` com o schema no prompt, sempre validando com o Pydantic, e lembra o formato aceito. **Falta, só com chamada real:** ver qual desses formatos o OVH aceita com `gpt-oss-120b` (a doc não cita `strict` nem testa esse modelo) e escolher um modelo `:free` do Kilo (a lista muda) | F1-T02 | Adaptador OpenAI compatível testado com `MockTransport`; Kilo desligado e sem modelo por padrão |
| Registro do app Meta, Página do Facebook e app review | F5-T07 | Publisher testado com a Meta simulada |
| Criar tag, `GH_TOKEN` e primeiro *release* (rascunho) no GitHub | F2-T09, passo 6 | `release.yml` escrito e validado como YAML; `pnpm dist` roda local, sem `--publish` |
| Instalar o `Auto-Channel-Setup-0.1.0.exe` na sua máquina e conferir se pede administrador, se mostra licença e pasta, e se o app abre com o onboarding | F2-T09, passo 5 | Instalador gerado e conferido em `desktop/release/win-unpacked` (pacote sem instalação); o instalador NSIS não foi instalado nesta máquina |
| Testes na VM Windows limpa do instalador de manutenção (F2-T10a): instalar, rodar de novo, escolher Atualizar, Reparar e Desinstalar | F2-T10a, passo 6 | Código, NSIS e testes de texto prontos; o `Auto-Channel-Setup` compila sem avisos no Linux, mas não foi executado no Windows |
| Refazer o `.exe` do backend (PyInstaller) e testar `--repair` empacotado no Windows (arquivo apagado, banco travado, PID órfão) | F2-T11, passo 7 | `--repair` testado no Python com fixtures e pelo CLI real; o binário empacotado não foi gerado |
| Testes na VM Windows da desinstalação: "Manter meus dados" (tudo permanece), "Remover tudo" (zip antes da remoção, `%APPDATA%\Auto-Channel` apagado, Run sem a entrada), e `Auto-Channel uninstall.exe /S --delete-app-data` (deve recusar e não apagar nada) | F2-T13a, passo 5 e F2-T13b, passo 5 | Código, NSIS e testes de texto da ordem de remoção prontos; sem execução no Windows |
| Fechar no `X` e clicar no ícone da bandeja, sair com render ou envio em andamento, e ícone definitivo da bandeja | F2-T06, passos 2 e 3 | Menu, regra de fechar e fluxo de saída testados; ícone atual é provisório; `resources/icons` precisa entrar no pacote (F2-T09) |
| Desinstalar mantendo dados, reinstalar e confirmar que o app abre direto na Esteira, sem onboarding (F2-T14) | F2-T14, passo 5 | Migração, detecção de dados, KEK ilegível e banner testados com fakes e pelo `serve` real; a reinstalação no Windows não foi feita |
| Testar na VM: botão Modificar em Aplicativos instalados, e os comandos `/S`, `/S /repair`, `/S /uninstall /keepdata` e `/S /uninstall` (F2-T10b, passo 5) | F2-T10b, passo 5 | Parâmetros e registro de Modificar testados pelo texto do instalador; o `.exe` compila sem avisos, mas não foi executado no Windows |
| Testar na VM o reparo pelo app (Configurações, Sobre: Reparar com confirmação, log e reinício do backend) e o pacote de diagnóstico aberto no Windows (F2-T12, passo 3 e 4) | F2-T12, passos 3 e 4 | Repair em Node, tela e pacote testados com fakes; o reparo real com `autochannel-server.exe` e o diálogo do Windows não foram executados |
| Validar as vozes Piper: ler a licença do modelo e do conjunto de dados de cada voz, marcar `commercial_use_ok` e preencher os SHA-256 (baixar uma vez e calcular) em `backend/src/autochannel/providers/tts/piper_catalog.json`. Enquanto isso o catálogo fica vazio (F2-T15, passo 2) | F2-T15, passo 2 | Catálogo, validação e download testados com fakes; nenhuma voz está liberada até essa validação |
| Testar na VM o atalho na área de trabalho, o início com o Windows e o download de uma voz validada (F2-T15, passos 1, 3 e 5) | F2-T15, passo 7 | Código e testes prontos; a execução no Windows e a rede real não foram feitas |
| Fluxo de backup e restauração no desktop (IPC, diálogos, parada e reinício do supervisor) e revisão do `security-auditor` (zip slip, destino do arquivo, IPC) | F2-T08, passos 5 e 7 | Backend, API e tela `/settings/backup` prontos e testados; a restauração fica desativada fora do desktop. Depende de `runTool` (F2-T07, passo 4), que ainda não existe |
| `tofu plan`/`apply`, `docker push` ao ECR, primeira invocação real do Lambda, domínio e primeiro `setup` do painel (**só se a F6 for usada**) | F6-T03b, F6-T04a (passo 7), F6-T04b (passo 6), F6-T05 | IaC validada com `tofu validate`; testes com `moto` e `FakeLambdaClient` |

**Pendências da revisão da Fase 3 (PRs #90, #91 e #99, todos mesclados).** A auditoria da F3 foi corrigida nos P0, P1 e P2. O que sobrou fica aqui, em três grupos. Nada abaixo bloqueia o uso local com fakes.

*Exige conta, chave ou GPU (ação do usuário):*

- **Pixabay com chave real:** gravar cassetes (sem a chave, que vai na query) e conferir o `preview_url` (`videos.<tamanho>.thumbnail`), o cache de 24 h e o limite de 100 requisições por 60 s. O contrato foi conferido na documentação oficial em 25/11/2026, mas nunca contra a API real. Em `providers/stock/pixabay.py` e `providers/stock/cache.py`.
- **Veo com chave real:** confirmar o teto de 300 MB no download em streaming (só vale quando a SDK devolve URI do host Google Files; senão o teto é checado depois de o arquivo estar na memória) e o custo real contra `usage_records`. Em `providers/video/veo.py`.
- **YouTube real:** conferir a anti-duplicata de resposta (`comments.list`, 1 unidade de cota) e o custo na cota. Em `pipeline/engagement.py`.
- **F3-T24 (ComfyUI):** já listada acima; precisa de GPU.

*Código sem conta externa, ainda não feito (backlog; cada item pode virar uma tarefa pequena):*

- **Cenas travadas ao regenerar o roteiro (F3-T03):** `pipeline/script.py` recria todas as cenas, sem preservar as travadas. O rebase do editor já trata cena `locked` (conflito `scene_locked_changed`), mas a regra de não reescrever a cena travada na geração do roteiro ainda falta.
- **Máscara da URL do Pixabay nos logs:** o download já não cita a URL em erros e a mensagem de erro é sanitizada, mas `docs/conformidade/politicas-plataformas.md` ainda registra que não há máscara da URL (a chave vai na query) nos logs estruturados. Confirmar e fechar o texto.
- **Cache de buscas de stock sem `project_id`:** a tabela `stock_search_cache` guarda respostas públicas dos bancos de mídia, compartilhadas entre projetos para não gastar cota duas vezes (justificado em `docs/MODELO-DADOS.md`, no molde de `rate_buckets`). Isso foge da regra "toda tabela de domínio tem `project_id`"; decidir se mantém ou separa por projeto.
- **Crossfade no render direto do roteiro:** só entra em jogo se o roteiro (`Scene` e o schema do LLM) ganhar transições; hoje o vídeo direto sai com cortes secos e o mestre seco bate com ele.
- **Teste intermitente:** `test_range_e2e::test_range_across_a_transition_matches_the_final_frame_by_frame` falhou uma vez em uma rodada de agente (`assert render is not None`) e não reproduziu (6 de 6 isolado e na suíte completa). Se voltar, investigar a remontagem do áudio em `pipeline/timeline.py` (`_audio_follows`).

*Concluído nesta revisão e removido daqui:* download de Pexels/Pixabay com erros tratados; anti-duplicata do YouTube paginada (a confirmação com a API real segue acima); `allow_remote` do ComfyUI com resolução de DNS; cache de stock persistente; `GET /timeline` sem escrita; autosave por inatividade; mensagem ao mover clipe com transição; cena `locked` no rebase; hash da junção sem legenda; ficha F3-T13 do xfade; `scene_id` no contrato das cenas; restaurar versão do editor e `Button` no Histórico; "Nova sugestão" e filtro de plataforma nos Comentários; prévia vazia do Pixabay no `CandidatePicker`.

*Decisões suas:*

- **Curva do crossfade de áudio:** hoje triangular (`CROSSFADE_CURVE = "tri"`), que pode deixar um vale de volume entre vozes sem relação; potência constante evita isso. Trocar é uma linha e a receita no hash invalida o cache.
- **Cor dos segmentos:** as primárias são só marcadas, sem conversão de gamute (o `out_primaries` do `scale` passa por `rgba64le`, caro para hardware modesto), e HDR/BT.2020 de origem não é convertido. Decidir se vale o custo. Proxies e mezzanine não foram normalizados (não são segmentos concatenados); o cabeçalho ASS não tem `YCbCr Matrix`.
- **Prioridade `preferred` do `AutoRules`** (regra automática de vídeo por IA): não foi exposta, pelo risco de mudar a semântica de provedores permitidos.
- **CI da `main` sem confirmação:** o #99 foi mesclado em 25/11/2026 com o CI do GitHub Actions fora do ar em todo o repositório (jobs morrem em 2 a 4 s, sem passos nem logs, até na `main`). O conteúdo foi validado só localmente (backend 2188 testes, frontend 682, Playwright 12). Quando o Actions voltar (Settings → Billing, githubstatus.com), reexecutar o CI da `main` e conferir que os 4 jobs ficam verdes. A suíte completa do backend não foi repetida depois do último merge da `main` no #99.

## 6. Estratégia de testes

| Fase | O que testar | Tipos |
|---|---|---|
| F0 | Segurança local (Host, Origin, token, rebinding, CSRF), isolamento por projeto, criptografia, settings por escopo, fila (reserva atômica com tarefas concorrentes, lease expirado, retries), token bucket (RPD persistido, `run_after`) | Unitário + integração com **SQLite em arquivo** (WAL), nunca `:memory:` |
| F1 | Máquina de estados, validação do LLM, alinhamento (casamento texto × transcrição), áudio mestre, grade de quadros, compilador (**golden files**), concatenação sem desvio, legendas por segmento, conformidade, publisher com fake HTTP | Unitário, contrato de adaptadores, render real curto (1–3 s) com o FFmpeg fixado, E2E com fakes |
| F2 | Supervisor, token por instância, `safeStorage`, backup e restauração, `--repair` (banco corrompido em fixture, locks órfãos) | Vitest (main process) + integração + fumaça manual em VM |
| F3 | Hash independente de posição, junções de transição, operações da timeline (golden), *rebase*, classificação de comentários | Unitário + golden + E2E Playwright (temas claro e escuro) |
| F4 | Agregações, insights com cassetes | Unitário + snapshot de UI |
| F5 | Cada publisher contra cassetes (sem segredos), upload em partes e retomada, QuotaMeter | Contrato + integração |
| F6 | Protocolo do agente, handler Lambda local, assinatura HMAC | Integração |

- **Cobertura mínima: 80%** no backend, no frontend e no desktop.
- **Nunca** chamar APIs reais ou pagas em testes. Use fakes ou cassetes; teste real só com `@pytest.mark.live`, fora da suíte padrão.
- O CI usa o **mesmo FFmpeg** do `ffmpeg.lock`.

## 7. Riscos e mitigação

| Risco | Impacto | Prob. | Plano de ação |
|---|---|---|---|
| Auditoria da YouTube API demorar ou ser negada | Alto | Média | Pedido na Etapa final (F0-T22 a F0-T24, F1-T30), depois do uso local; até lá, exportação para publicação manual (F1-T25) |
| Refresh token expirando (consentimento em modo Teste) | Alto | Média | Consentimento "Em produção" (F0-T22, Etapa final) |
| Hardware local insuficiente | Alto | Média | Perfil 720p, 1 slot, encoder de HW, storyboard antes do render; Lambda na F6 |
| Edge-TTS parar de funcionar | Médio | Média | Piper + faster-whisper como caminho completo (F1-T08, F1-T09) |
| Limites do Gemini free tier | Médio | Alta | Token bucket antes da chamada (F0-T14), fallback, cache |
| Desvio de áudio/vídeo ou glitches nas emendas | Alto | Média | Áudio mestre, grade de quadros, normalização rígida, checagem de duração (F1-T16 a F1-T19) |
| Licença GPL do FFmpeg | Médio | Média | Executável separado, aviso e oferta de fonte (F0-T02); validar com orientação jurídica se houver dúvida |
| Licença de vozes Piper restringir uso comercial | Médio | Média | Só vozes com licença compatível, baixadas sob demanda com licença exibida (F2-T15) |
| NSIS customizado mais caro que o previsto | Médio | Alta | Componentes no app; manutenção só com Reparar e Desinstalar; tarefas divididas (F2-T10a a F2-T13b) |
| Instalador sem assinatura (SmartScreen) | Médio | Alta | F2-T16; hash publicado; guia |
| Reparo ou desinstalação apagar dados | Alto | Baixa | `--repair` nunca toca dados; "remover tudo" com backup; VM (F2-T17) |
| Disco cheio | Médio | Alta | Retenção por estado, cota e limpeza manual (F1-T28) |
| Instagram resumable exigir tipo de login específico | Médio | Média | Spike (F5-T03) e fallback de URL temporária (F5-T06) |
| X sem upload no tier gratuito | Baixo | Alta | Spike (F5-T08); adaptador condicional |
| Editor de timeline crescer demais | Alto | Alta | Escopo fechado (F3-T11a a F3-T21); sem keyframes livres nem efeitos de cor |
| Veo mudar preço, modelo ou ser descontinuado | Médio | Alta | Modelo e preço editáveis; teto mensal; fallback |
| Custos da F6 após o Free Tier | Médio | Alta | F6 opcional; sem RDS, NAT ou KMS; custos documentados (F6-T06) |
| Projeto solo perder ritmo | Médio | Média | Tarefas de até 1 dia, `/next-task`, marcos demonstráveis |

## 8. Definição de pronto (DoD)

Uma tarefa só está concluída quando:
1. O código segue `.claude/rules/`.
2. Lint e typecheck da parte alterada passam: backend (`ruff`, `mypy`), frontend e desktop (`pnpm lint`, `pnpm typecheck`).
3. Há testes novos ou ajustados, a suíte passa e a cobertura continua ≥ 80% (backend, frontend e desktop).
4. Nenhuma API real ou paga é chamada nos testes, e nenhum segredo foi commitado.
5. Migrações Alembic foram criadas e testadas (upgrade e downgrade, modo batch) quando houve mudança de modelo.
6. Os docs afetados foram atualizados (`ARQUITETURA`, `MODELO-DADOS`, `UI-UX`, ADR).
7. A UI funciona nos temas claro e escuro e por teclado (quando houver UI).
8. Se a tarefa muda algo visível ao usuário, o capítulo do **manual** (`docs/manual/`) foi atualizado.
9. O commit segue Conventional Commits e a tarefa está marcada `- [x]`.
10. Se a tarefa tem ficha em `docs/plano/`, todos os passos foram feitos na ordem, cada `Verifique:` foi rodado e a saída real consta no relatório final (modelo em `docs/plano/README.md` §6).

## 9. Cronograma

As estimativas somam dias de trabalho focado. As datas dependem da sua dedicação semanal: `[PREENCHER]`.

| Fase | Esforço estimado | Início | Fim |
|---|---|---|---|
| F0, Fundação | ~23d | [PREENCHER] | [PREENCHER] |
| F1, MVP YouTube | ~31,5d | [PREENCHER] | [PREENCHER] |
| F2, App desktop | ~17,5d | [PREENCHER] | [PREENCHER] |
| F3, Produção avançada | ~30d | [PREENCHER] | [PREENCHER] |
| F4, Inteligência | ~13,5d | [PREENCHER] | [PREENCHER] |
| F5, Omnichannel | ~10,5d | [PREENCHER] | [PREENCHER] |
| F6, Nuvem (opcional) | ~10,5d | [PREENCHER] | [PREENCHER] |
| Etapa final, trilha externa | ~5d | [PREENCHER] | [PREENCHER] |

## 10. Próximos passos imediatos

A F0 está concluída no código (T01 a T21 e T25 a T27). As tarefas que dependem de contas externas (F0-T22 a F0-T24) foram para a **Etapa final**, junto com as demais de ação externa (F1-T30, F2-T16, F4-T09, F5-T03, F5-T08, F5-T23 e F5-T26). O primeiro uso é local. Em ordem:

1. Comece a F1 pelas fichas em `docs/plano/F1-*.md`, conferindo os nomes reais da F0 (ver o aviso no topo de F1-1).
2. Ao fechar cada fase, rode `/detail-phase <próxima fase> revisar` antes de começá-la.
3. Deixe a **Etapa final** (§5) para depois do uso local validado. Ela só exige o código das fases anteriores pronto.

> Pendências da F1-T23 (registradas na revisão de segurança): (1) a revogação do refresh token
> no Google na reconexão e na desconexão já existe atrás da porta `TokenRevoker` (chamada direta, não
> via job e rate limiter; a revogação real fica na Etapa final); (2) a FK de `social_accounts.oauth_client_credential_id` para
> `credentials` não entrou na migração 0018 (o SQLite não adiciona FK sem recriar a tabela).
