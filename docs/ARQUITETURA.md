# Arquitetura: Auto-Channel

> Status: **v0.2** (17/11/2026). Revisada após duas revisões técnicas, cujas decisões estão em §9 (ADR-012 a ADR-016 e revisões dos ADRs 002 a 007 e 011).
> Fontes: `docs/referencia/yt-automator-spec.md` e `docs/referencia/plano-youtube-saude-mental.md`.
> Autor: jherodek, jmarcuss@gmail.com. Licença: Apache 2.0.

O Auto-Channel nasce do YT-Automator (um canal, só YouTube) e passa a ser uma **plataforma com vários canais e várias redes sociais**. Cada canal é um **Projeto** isolado, com nicho, identidade visual, voz, prompts, credenciais e cotas próprios. A instalação principal é um **app desktop** de um único usuário (ADR-011, ADR-012).

---

## 1. Decisão de stack

### 1.1 Stack recomendada

| Camada | Escolha | Motivo |
|---|---|---|
| Backend / API | **Python 3.12 + FastAPI** (Uvicorn), Pydantic v2 | Mantém a spec original. Python tem o melhor ecossistema de mídia e IA: SDKs do Google, FFmpeg, Pillow, faster-whisper. |
| ORM / migrações | SQLAlchemy 2.0 (async) + Alembic (modo *batch* para SQLite) | Um modelo portável entre SQLite e PostgreSQL. |
| Banco de dados | **SQLite em modo WAL** (`aiosqlite`, `busy_timeout`, `foreign_keys=ON`) | Um usuário e um processo por instalação. Dispensa empacotar, iniciar, atualizar e reparar um servidor de banco no Windows. O backup é um arquivo. Ver ADR-002. |
| Banco (opcional, futuro) | PostgreSQL 16 | Só se um dia houver vários nós escrevendo. O SQL portável (§1.3) mantém essa porta aberta, mas nenhuma fase depende dele. |
| Fila de tarefas | **Fila própria no banco** (tabela `jobs`) atrás da interface `JobQueue`, com **rate limiting por token bucket** | Sem Redis nem Celery. Enfileira na mesma transação da mudança de estado e respeita os limites das APIs gratuitas antes de chamar, em vez de só reagir a erro 429. Ver ADR-003. |
| Processo | **Um processo** por instalação: API + worker + agendador no mesmo event loop; trabalho pesado em subprocess (FFmpeg) ou `asyncio.to_thread` | SQLite com um único escritor, SSE em memória e menos peças para supervisionar no desktop. |
| Agendador | APScheduler dentro do processo | Publicação agendada, comentários, analytics, renovação de tokens, limpeza de disco. |
| Motor de vídeo | **FFmpeg com versão fixada** (`ffmpeg.lock`) + Pillow | Filter graphs gerados de uma *Timeline JSON*. O mesmo binário em dev, CI e app (ADR-015). Sem MoviePy na composição. |
| Legendas | ASS gerado de *word timings*. Timings nativos do TTS quando existirem; **alinhamento forçado com faster-whisper** como caminho universal (ADR-016) | Legendas sincronizadas para qualquer provedor de voz (Edge-TTS, Piper, Gemini TTS, ElevenLabs). |
| Frontend | **React 18 + Vite + TypeScript**, Tailwind CSS, shadcn/ui (Radix), TanStack Query, React Router, dnd-kit, Lucide Icons | Interface de produtividade com componentes acessíveis. O modo escuro usa a estratégia `class` do Tailwind com tokens CSS. |
| Desktop | **Electron** + electron-builder (NSIS por usuário) + electron-updater | Instalação principal (ADR-011). |
| Tempo real | Server-Sent Events (SSE) com *pub/sub* em memória | Progresso de jobs e Kanban ao vivo. |
| Empacotamento | `uv` (Python), `pnpm` (frontend/desktop), Docker Compose (dev), PyInstaller (sidecar) | |
| Qualidade | Ruff, mypy, pytest; ESLint + Prettier, Vitest, Playwright | |
| IaC (F6 opcional) | OpenTofu | EC2, S3, Lambda e IAM. Sem RDS e sem NAT Gateway (§2.4). |

### 1.2 Alternativas descartadas

| Alternativa | Por que não |
|---|---|
| PostgreSQL embutido no desktop | `initdb`, permissões de pasta, antivírus bloqueando binários, portas, atualização de versão maior e reparo dentro de um app de usuário final geram muito custo de suporte. Um processo e um usuário não precisam de servidor de banco. |
| Node.js/NestJS + BullMQ | Ecossistema de mídia e IA mais fraco; a spec já está em Python. |
| Celery + Redis | Serviços residentes extras e broker exposto. Desnecessário com um processo. |
| MoviePy para composição | Uso alto de memória, inviável em hardware modesto. |
| Instalador MSI | Repara nativamente, mas é incompatível com o electron-updater. |
| Kubernetes / ECS | Desproporcional para um mantenedor solo e para o orçamento zero. |

### 1.3 Regras de portabilidade do banco

- Tipos lógicos no `MODELO-DADOS.md` → SQLAlchemy: `JSONB`/`TEXT[]` → `JSON`, `UUID` → `Uuid`, `BYTEA` → `LargeBinary`, `TIMESTAMPTZ` → `DateTime(timezone=True)` sempre gravado em UTC.
- Proibido no código: `SKIP LOCKED`, `LISTEN/NOTIFY`, advisory locks, operadores JSON específicos de um banco. Recursos específicos ficam atrás de interfaces (`JobQueue`, `EventBus`).
- Migrações Alembic com `render_as_batch=True`, testadas em upgrade e downgrade. Elas **rodam na subida** (`autochannel serve`, `autochannel migrate` e o `CMD` do container), então um banco novo já nasce com o schema; o CI roda `alembic upgrade head` e `alembic check` para garantir que as migrações batem com os modelos.

---

## 2. Local x online: análise de hospedagem

### 2.1 O problema central: renderizar vídeo

Uma renderização típica tem 1080p, 16:9, 2 minutos, H.264, legendas queimadas e áudio com *ducking*. Ela consome **2 a 4 vCPUs com folga por vários minutos** e de 300 MB a 1,5 GB de RAM, e a esteira ainda gera a versão vertical (9:16).

As instâncias Free Tier do EC2 (t2.micro: 1 vCPU e 1 GiB; t3.micro: 2 vCPUs e 1 GiB) são **burstable**: a linha de base é **10% de CPU por vCPU**, sustentada por créditos. Um vídeo pode esgotar os créditos sozinho. Depois disso a renderização passa a levar dezenas de minutos, e com 1 GiB a chance de OOM é alta.

> ⚠️ **Armadilha de custo:** a família T3 é lançada no modo **`unlimited`** por padrão. Uso sustentado acima da linha de base vira **cobrança de créditos excedentes**. No modo online, configure a instância como **`standard`**.

### 2.2 Comparativo

| Critério | Local (desktop) | Online: só EC2 micro | Online híbrido (F6 opcional) |
|---|---|---|---|
| Custo | Zero | Free Tier por tempo limitado; depois, pago | Free Tier por tempo limitado + Lambda *always free* |
| Renderização | CPU/GPU do PC (perfil para hardware modesto) | **Inviável** para 1080p em volume | Agente local (principal) + Lambda por segmento (reserva) |
| Disponibilidade | Com o PC ligado (bandeja e auto-início) | 24/7 | Painel 24/7 |
| Publicação agendada | YouTube `publishAt` funciona com o PC desligado | 24/7 | 24/7 |
| OAuth | Loopback; relay HTTPS estático para quem exige HTTPS (ADR-013) | HTTPS nativo | HTTPS nativo |
| Segurança | API só em `127.0.0.1`, com token por instância (ADR-012) | Exposto: login, HTTPS, hardening | Exposto; agentes só fazem chamadas de saída |

### 2.3 Recomendação (ADR-006, ADR-011)

Restrições do dono do projeto: **orçamento zero** e **hardware local limitado**.

1. **Instalação principal: app desktop em Electron.** Empacota o backend Python (processo único), SQLite, FFmpeg fixado e a SPA React. Mesmo num PC modesto, renderiza mais rápido que um t3.micro, e o custo é zero para sempre.
2. **Perfil para hardware limitado** (padrão): 720p, preset `veryfast`, um slot de render, prioridade baixa de processo e encoder de hardware (NVENC/QSV/AMF) quando houver GPU.
3. **24/7 sem servidor:** bandeja + "iniciar com o Windows". O YouTube publica via `publishAt` com o PC desligado, depois que o projeto de API for auditado (§5.5).
4. **Fase final opcional (F6):** render no Lambda e painel 24/7 num EC2 micro para TikTok, Instagram e X. **O custo zero da F6 só vale durante o Free Tier** (§2.4).
5. **Nunca** renderizar 1080p em volume dentro do t2/t3.micro.

O perfil é escolhido por variável de ambiente: `DEPLOY_PROFILE=desktop|dev|hybrid`, `RENDER_BACKENDS=inline,agent,lambda`. O Docker Compose é só o ambiente de desenvolvimento.

### 2.4 Orçamento da AWS (somente F6, opcional)

> ⚠️ **O que é gratuito e por quanto tempo.** Desde **15/07/2025**, contas AWS novas entram no **Free Plan baseado em créditos** (até US$ 200, por 6 meses ou até os créditos acabarem). Contas mais antigas mantêm o Free Tier clássico de **12 meses** (EC2, EBS, S3, ECR). **Só o Lambda (400.000 GB-s + 1 M req/mês) e o CloudFront são *always free*.** Passado o período, EC2 + EBS + S3 + IPv4 custam cerca de **US$ 14/mês** na estimativa do [guia de implantação](../docs/guias/implantacao-aws.md) (preços não confirmados online; revisar antes de ativar). Isso é uma **exceção explícita** ao orçamento zero, aceita só se você ativar a F6. Confirme os valores em <https://aws.amazon.com/free/>.

| Recurso | Uso | Gratuidade | Cuidados |
|---|---|---|---|
| EC2 t3.micro | Painel: o mesmo processo único do desktop, com SQLite no EBS | Free Tier temporário | Modo `standard`; swap de 2 GB; Caddy para HTTPS |
| EBS gp3 | SO + SQLite + temporários | Free Tier temporário (30 GB) | |
| Banco | **SQLite no EBS + backup contínuo para S3 (Litestream)** | — | **Sem RDS**: um processo dispensa servidor de banco e a RAM fecha com folga |
| S3 | Entrega de insumos e saídas aos agentes e ao Lambda; backup do SQLite | Free Tier temporário (5 GB) | Só área de troca (`render/`) e backup (`backup/`); o storage principal fica no EBS. Lifecycle: `render/` e intermediários 1 dia; `backup/` sem expiração |
| Lambda (container) | Render por segmento | **Always free** | **Fora de VPC**, sem acesso ao banco: recebe o payload e URLs pré-assinadas e devolve por callback HTTPS assinado. **Sem NAT Gateway** (~US$ 32/mês fora do Free Tier) |
| ECR | Imagem do render Lambda | Free Tier temporário (500 MB) | Imagem enxuta com o FFmpeg do `ffmpeg.lock` |
| SSM Parameter Store | KEK e segredos de infra | Parâmetros *standard* gratuitos | Evitar KMS com chave do cliente (US$ 1/chave/mês) |
| IPv4 público | Endereço do EC2 | 750 h/mês só no Free Tier clássico | Uma Elastic IP |

Orçamento de RAM do EC2 (1 GiB + 2 GB de swap): Caddy ~30 MB · processo Auto-Channel ~250 MB · Litestream ~20 MB · SO ~250 MB.

**Regras fixas do IaC:** nenhum recurso em subnet privada que exija NAT, Lambda sem `vpc_config`, nenhuma função acessa o banco e nenhum KMS CMK.

**Decisões do disparo ao Lambda (F6-T03b):** o segredo do callback (HMAC) é global, vem do ambiente do servidor (`LAMBDA_CALLBACK_SECRET`, preenchido pelo OpenTofu a partir do SSM SecureString) e nunca vai ao banco, à resposta da API nem ao log; o cliente da função não usa `boto3`. A cota mensal `render.lambda_monthly_gb_s` tem padrão 300.000 GB-s, com folga sob o *always free* citado acima, e o preço não foi confirmado online em 25/11/2026 (página da AWS fora da rede permitida). Teto de concorrência `render.lambda_max_concurrency`, padrão 5.

---

## 3. Visão geral da arquitetura

### 3.1 Diagrama de componentes

```mermaid
flowchart LR
  subgraph Desktop["App desktop (PC do usuário)"]
    UI["SPA React<br/>modo claro/escuro"]
    subgraph Proc["Processo Auto-Channel (127.0.0.1)"]
      API["API FastAPI /api/v1 + SSE"]
      ORCH["Orquestrador<br/>(máquina de estados)"]
      WRK["Worker + rate limiter"]
      SCHED["Agendador"]
      RND["Render inline<br/>(FFmpeg fixado)"]
    end
    DB[("SQLite WAL<br/>dados + fila")]
    FS[("Storage local")]
    CUI["ComfyUI (opcional, GPU)"]
  end

  subgraph Ext["Provedores externos"]
    GEM["Google Gemini / fallback"]
    TTS["Edge-TTS · Piper (local) · outros"]
    STK["Pexels / Pixabay"]
    VEO["Veo (opcional, pago)"]
    YT["YouTube Data + Analytics"]
    SOC["TikTok · Instagram · Facebook · X"]
  end

  subgraph Cloud["F6 opcional"]
    LMB["Lambda render<br/>(fora de VPC)"]
    S3[("S3 temporário")]
  end

  UI -- "token por instância" --> API
  API <--> DB
  ORCH --> DB
  WRK <--> DB
  SCHED --> DB
  RND <--> FS
  WRK --> GEM & TTS & STK & VEO & YT & SOC
  WRK --> CUI
  RND -. offload .-> LMB
  LMB <--> S3
  LMB -- "callback HMAC" --> API
```

### 3.2 Camadas do backend (arquitetura hexagonal)

```
autochannel/
├── api/            # Rotas FastAPI, segurança local, SSE, schemas de entrada/saída
├── domain/         # Entidades, máquina de estados, regras (sem I/O)
├── pipeline/       # Passos (steps) e orquestrador
├── jobs/           # JobQueue (SQLite), worker runtime, retries, leases, rate limiter
├── providers/      # Portas + adaptadores: llm/, tts/, align/, image/, video/, stock/
├── publishers/     # youtube/, tiktok/, instagram/, facebook/, x/ + quota
├── render/         # Timeline → FFmpeg, áudio mestre, legendas ASS, thumbnails, proxies
├── storage/        # LocalStorage, S3Storage (F6) + políticas de retenção
├── secrets/        # Criptografia de credenciais (AES-GCM, envelope)
├── scheduler/      # Cron jobs
├── repair/         # Diagnóstico e reparo (`--repair`)
└── agent/          # Render Agent remoto (F6)
```

Toda integração externa implementa uma **porta**: `LLMProvider`, `TTSProvider`, `AlignmentProvider`, `StockMediaProvider`, `ImageGenProvider`, `VideoGenProvider`, `Publisher`, `StorageBackend`. O adaptador é escolhido pelas Configurações, nunca pelo código.

### 3.3 Princípios

1. **Human-in-the-loop configurável.** Portões de aprovação por projeto (§5.3). O padrão é aprovar a pauta e o vídeo final.
2. **Idempotência** (ADR-003). Cada passo tem uma `idempotency_key` derivada dos insumos.
3. **Artefatos versionados e cache por hash** (ADR-004 – hash independente de posição): mover uma cena não invalida o render dela. Regra completa em MODELO-DADOS, tabela `render_segments`.
4. **Configuração em camadas** (ADR-009): sistema → global → projeto → produção. Cada *namespace* declara em quais escopos aceita override.
5. **Custos, cotas e limites visíveis:** `usage_records` + `budgets` (teto por projeto e por provedor, com freio) e token buckets por provedor (ADR-003 – rate limiting).
6. **Integrações atrás de portas** (ADR-008) e **agendamento nativo quando existir** (ADR-010).
7. **Disco sob controle:** retenção por estado da produção, cota de disco e limpeza manual (§4.7).
8. **Rótulos de backend de render** iguais em código, logs e UI: `inline`, `agent`, `lambda` (ADR-004, ADR-005).

---

## 4. Pipeline, filas e workers

### 4.1 Passos do pipeline de produção

```mermaid
flowchart TD
  A[ideation.generate] -->|aprovação de pauta| B[script.generate]
  B --> B2[script.guardrails]
  B2 -->|aprovação de roteiro opcional| C[voice.synthesize<br/>áudio por cena]
  C --> C2[voice.align<br/>timings nativos ou faster-whisper]
  B2 --> D[assets.resolve<br/>stock / IA por cena]
  C2 & D --> SB[storyboard<br/>prévia estática + áudio]
  SB -->|aprovação de storyboard opcional| AM[audio.master<br/>narração + trilha + ducking + loudnorm]
  AM --> E[timeline.build<br/>16:9 e 9:16, grade de quadros]
  E --> F1[render.segments<br/>vídeo-only, fan-out]
  F1 --> F2[render.assemble<br/>concat -c copy + mux áudio mestre]
  B2 --> G[seo.generate]
  F2 --> H[thumbnail.generate<br/>3 variantes]
  F2 & G & H --> CK[compliance.check]
  CK -->|aprovação final| I[publish.schedule]
  I --> J[publish.upload<br/>upload direto por plataforma]
  J --> K[analytics.collect]
  K -->|d7 com curva de retenção| M[insights.generate]
  J --> L[engagement.fetch_comments]
```

### 4.2 Máquina de estados da Produção

Códigos em inglês; a UI exibe rótulos em português.

| Estado | Rótulo na UI | Spec original | Coluna do Kanban |
|---|---|---|---|
| `IDEA` | Ideia | `IDEIA_GERADA` | Ideias |
| `IDEA_APPROVED` | Pauta aprovada | `IDEIA_APROVADA` | Ideias |
| `SCRIPTING` / `SCRIPT_REVIEW` | Roteirizando / Revisar roteiro | — | Roteiro |
| `PRODUCING` / `STORYBOARD_REVIEW` | Produzindo / Revisar storyboard | `RENDERIZANDO` | Produção |
| `REVIEW` | Aguardando aprovação | `AGUARDANDO_APROVACAO` | Revisão |
| `SCHEDULED` / `PUBLISHING` | Agendado / Publicando | `AGENDADO` | Agendado |
| `PUBLISHED` | Publicado | `PUBLICADO` | Publicado |
| `EXPORTED` | Exportado para publicação manual | — | Publicado |
| `FAILED` | Falhou (com o passo) | — | Atenção |
| `ARCHIVED` | Arquivado | — | (oculto) |

Toda transição passa pelo `domain.ProductionStateMachine`, que valida pré-condições, grava `audit_logs` e enfileira os próximos jobs **na mesma transação**.

**Distribuição em várias redes (F5-T19):** agendar pela matriz aplica `start_distribution` (`REVIEW`/`SCHEDULED` → `PUBLISHING`, sem jobs: os envios são enfileirados na mesma transação). A produção só vai a `PUBLISHED` quando **toda** publicação da matriz chegou a um estado final (enviada, falha ou cancelada) e ao menos uma foi enviada; com todas falhas ela fica em `PUBLISHING`. Quem dispara o fechamento é o fim do envio, a falha tardia do `publish.poll` e o cancelamento (`pipeline/distribution_state.py`). Tentar de novo uma publicação depois de a produção já estar `PUBLISHED` a reabre (`reopen_distribution`, F5-T31) e o fim do envio a fecha de novo.

**Falha de job:** quando um job com `payload.production_id` falha de vez (`failed` ou `dead`, inclusive lease expirado sem tentativas), o worker aplica o evento `fail` na produção, com o tipo do job como passo, na mesma transação que grava a falha do job; a produção vai a `FAILED` e a ação `retry` volta ao estado do passo. Tentativas com retry pendente não alteram a produção. Produção que não está em `SCRIPTING`/`PRODUCING`/`PUBLISHING` (arquivada, em revisão, já `FAILED`) é deixada como está. `script.generate` aplica `start_script` no início, para a primeira geração já estar em `SCRIPTING`.

### 4.3 Fila no banco

- **Tabela `jobs`** com `type`, `payload`, `status` (`queued`/`leased`/`succeeded`/`failed`/`dead`/`cancelled`), `priority`, `run_after`, `attempts`, `max_attempts`, `rate_key`, `lease_owner`, `lease_expires_at`, `required_capability` (`io`, `ffmpeg`, `gpu`), `idempotency_key UNIQUE`, `parent_job_id`, `progress`.
- **Reserva atômica no SQLite:** transação `BEGIN IMMEDIATE` + `UPDATE jobs SET status='leased', lease_owner=?, lease_expires_at=? WHERE id = (SELECT id FROM jobs WHERE status='queued' AND run_after<=? AND required_capability IN (…) ORDER BY priority, created_at LIMIT 1) RETURNING *`. Com um único processo e o escritor serializado pelo WAL, não há corrida.
- **Rate limiting antes da chamada (token bucket):**
  - cada provedor e chave define limites: `rpm`, `tpm`, `rpd`, `concurrency` (ex.: Gemini free tier);
  - o worker só reserva um job cujo `rate_key` tem fichas. Sem fichas, o job recebe `run_after` = momento da próxima ficha e **não conta como tentativa**;
  - o consumo diário (RPD) é **persistido** (`rate_buckets`), sobrevive a reinícios e zera no fuso do provedor;
  - um 429 inesperado reduz o bucket dinamicamente (backoff adaptativo);
  - **transbordo para a reserva de LLM:** se o `rpm`/`rpd` local do LLM principal nega a ficha e há reserva habilitada (própria, OVH, Kilo), o worker pede ficha ao limitador **da reserva** (`rate_key` próprio; OVH anônimo = 2 req/min) e, se passar, reserva o job com `forced_reserve` (`ContextVar` lida por `ProviderRegistry.llm()`), que devolve só aquela reserva. Sem reserva com ficha, o job espera como antes. Evento `reserve_on_local_limit` e log `llm_reserve_on_local_limit` (job, reserva, motivo). Um 429 real (`penalty`) não transborda: segue esperando.
  Aprovar 10 pautas de uma vez forma uma fila ordenada, sem rajada de erros.
- **Retries:** backoff exponencial com jitter, com política por tipo (erro de validação não repete).
- **Ceifador:** lease expirado volta para `queued`; depois de `max_attempts` o job vai para `dead`.
- **Eventos:** `EventBus` em memória alimenta o SSE.

### 4.4 Estratégia de renderização (ADR-004)

1. **Áudio mestre primeiro (`audio.master`).** O passo concatena a narração de todas as cenas, mixa a trilha com *ducking* (`sidechaincompress`), normaliza o volume (`loudnorm`, alvo de -14 LUFS configurável) e grava um arquivo único. As fronteiras de cada cena são **medidas no áudio real** (`ffprobe`), nunca estimadas pelo roteiro.
2. **Grade de quadros.** As fronteiras são convertidas para quadros pela regra cumulativa `frame_i = round(t_i × fps)`, e a cena *i* recebe `frame_{i+1} − frame_i` quadros exatos. A soma dos segmentos é igual à duração do áudio ± 1 quadro, sem acumular desvio.
3. **Segmentos só de vídeo, sem áudio.** Cada cena é renderizada com o número exato de quadros (`-frames:v`) e **normalização rígida**, igual para todo segmento, inclusive os de junção: mesmo encoder e preset, `fps` constante, `-video_track_timescale 90000`, `yuv420p`, resolução, perfil/nível H.264, GOP fechado e keyframe no primeiro quadro. A **cor** também é normalizada: o fim de todo grafo converte matriz e faixa para BT.709 com faixa limitada (`scale=out_color_matrix=bt709:out_range=tv`; fonte sem tag é lida como BT.601) e marca o quadro com `setparams` (primárias e transferência BT.709, só marcadas, sem conversão de gamute, que é cara demais para hardware limitado); o encode grava `-colorspace`/`-color_primaries`/`-color_trc`/`-color_range`. Assim todo segmento sai com as mesmas tags, seja qual for a fonte, e o filtergraph não é reiniciado na troca de segmento. Os parâmetros vêm do perfil de render e entram no hash, junto com a versão da receita de cor (`COLOR_RECIPE_VERSION`).
4. **Legendas por segmento.** As *cues* ASS são cortadas na fronteira da cena: uma frase nunca atravessa duas cenas, porque o chunker de legendas quebra na fronteira. Cada segmento queima só as suas cues, em tempo local.
5. **Transições em segmentos de junção.** Uma transição de duração *d* entre A e B gera um segmento próprio J(A,B) de *d* quadros com o `xfade` entre A[fim−*d*/2 : fim+*d*/2] e B[início−*d*/2 : início+*d*/2] (sobras do clipe fonte ou o quadro repetido). O `xfade` usa `duration = (d − 1)/fps` e `offset = 0`, para que o último quadro de J já seja 100% B (com `d/fps` sobraria um resto de A e o corte para B seria visível). A e B são renderizados já sem os *d*/2 quadros de cada lado. O hash de J cobre só o que aparece nele (clipes, pontos da fonte, tipo e duração da transição, perfil), sem legendas nem textos: trocar ou aparar o clipe de A invalida só A, J(A−1,A) e J(A,B), **nunca a cascata inteira**; mexer só na legenda de A invalida só A.
6. **Hash independente de posição:** `segment_hash = H(insumos da cena, cues locais, duração em quadros, transição de entrada e saída, perfil de render (com a receita de cor), versão do FFmpeg)`. O início absoluto não entra no hash, então mover, aparar outra cena ou inserir cena antes não invalida o segmento.
7. **Montagem:** `concat demuxer -c copy` dos segmentos de vídeo + mux do áudio mestre (`-c:v copy -c:a aac`) com `-shortest` desligado. Ao final, uma checagem compara a duração de vídeo e de áudio (tolerância de 1 quadro) e falha o job se divergirem.
8. **Áudio que segue a edição (ADR-019).** Quando o editor muda duração ou ordem dos clipes, o mestre é remontado: cada clipe é uma peça com o trecho da narração da sua cena (`scene_offset` + `frame_count`, silêncio no que passar), cortada por amostra na grade cumulativa. As fronteiras são medidas de novo nas peças, e o mestre tem exatamente os quadros da timeline. Junção com transição de vídeo (xfade de `d` quadros) vira *crossfade* de áudio (`acrossfade`, curva triangular) da mesma duração, centrado na fronteira como o segmento de junção: a peça de saída continua `d/2` quadros além do fim e a de entrada começa `d/2` antes (narração da cena ou silêncio), e as duas se sobrepõem em `d` quadros; a soma das peças não muda. Corte sem transição continua seco.
9. **Backends:** `inline` (desktop, padrão), `agent` (F6) ou `lambda` (F6), escolhidos em ordem configurável.
10. **Lambda (estimativa a validar):** uma cena de 8 s em 720p usa ~30–60 GB-s com 3 GB de RAM, o que dá centenas de produções/mês dentro do *always free*.

### 4.5 Processo e capacidades

| Componente | Onde roda | Capacidades | Concorrência |
|---|---|---|---|
| Processo Auto-Channel (API + worker + agendador) | Desktop, dev (Compose) ou EC2 (F6) | `io`, `ffmpeg` | asyncio; slots de render pelo perfil (1 em hardware modesto) |
| ComfyUI (opcional) | Mesmo PC ou outro na rede local | `gpu` | 1 |
| Render Agent (F6) | Outro PC com FFmpeg ou GPU | `ffmpeg`, `gpu` | Slots configuráveis |
| Lambda (F6) | AWS, fora de VPC | `ffmpeg` (segmentos) | Teto configurável (padrão 5) |

### 4.6 Fluxo de um job de render remoto (F6)

```mermaid
sequenceDiagram
  participant O as Orquestrador
  participant DB as SQLite (jobs)
  participant AG as Render Agent / Lambda
  participant S as S3
  participant API as API pública (F6)
  O->>DB: INSERT jobs(render.segment × N)
  AG->>API: POST /agents/lease (long-poll, caps)
  API->>DB: reserva atômica
  API-->>AG: job + URLs pré-assinadas (GET insumos, PUT saída)
  AG->>S: baixa insumos
  loop a cada 15 s
    AG->>API: heartbeat(progresso)
  end
  AG->>S: PUT segmento.mp4
  AG->>API: complete(hash, quadros, sha256) assinado
  API->>DB: succeeded; todos prontos → render.assemble
```

### 4.7 Gestão de disco

| Situação | Regra padrão (configurável) |
|---|---|
| Original de stock baixado | Escolhe a variante na resolução do perfil (nunca 4K se o perfil é 720p) e recorta só o trecho usado (*mezzanine* leve). O original é apagado depois que o segmento renderiza |
| Segmentos e proxies | Mantidos enquanto a produção estiver ativa |
| Produção publicada ou exportada | Intermediários apagados na hora; render final apagado 7 dias depois |
| Produção abandonada (sem atividade há 14 dias, fora de `PUBLISHED`) ou `FAILED` há 7 dias | Intermediários e mídia baixada apagados; roteiro, narração e metadados mantidos (re-render possível) |
| Produção arquivada | Só metadados |
| Cota de disco do app (padrão 20 GB) | Alerta em 80%; a 100%, novos downloads e renders pausam até liberar espaço |

O job `storage.cleanup` roda diariamente. A tela Configurações › Armazenamento mostra o uso por projeto e por tipo, e tem o botão **Limpar cache de mídia** (apaga o que é regenerável, com prévia do espaço liberado).

---

## 5. Módulos funcionais

### 5.1 Estratégia e roteiro (IA de texto)

- **Provedor principal:** Google Gemini API (modelo configurável). **Fallback:** endpoint compatível com a OpenAI (ex.: Kilo Gateway). Ambos passam pelo rate limiter (§4.3).
- **Saídas estruturadas** com JSON schema validado por Pydantic; uma nova tentativa com o erro como feedback.
- **Prompts versionados** (`prompt_templates`) por tipo: ideação, série, roteiro longo, Short, prompts de imagem e vídeo, SEO por plataforma, texto de thumbnail, análise de retenção, resposta a comentários.
- **Guardrails por nicho** com relatório (`guardrail_report`), que **bloqueiam o avanço** se houver violação grave.
- **Laço de retenção:** a curva de retenção do YouTube Analytics (D+7) gera *insights* para os próximos prompts.

### 5.2 Produção audiovisual

| Recurso | Adaptadores | Observação |
|---|---|---|
| TTS | Edge-TTS (gratuito, **API não oficial**; timings nativos), Piper (local; **sem timings**), Gemini TTS, ElevenLabs | Perfil de voz por projeto. Vozes Piper só com licença compatível com uso comercial, baixadas sob demanda com a licença exibida |
| Alinhamento | **faster-whisper** (modelo pequeno, CPU int8, baixado sob demanda) | Caminho universal quando o TTS não fornece timings. Como o texto é conhecido, as palavras transcritas são casadas com o roteiro (ADR-016) |
| B-roll | Pexels, Pixabay (gratuitos, atribuição registrada) | Variante na resolução do perfil (§4.7) |
| Imagem por IA | Gemini/Imagen ou outros por adaptador | Ken Burns sobre imagens |
| Vídeo por IA | **ComfyUI local** (Wan 2.2 5B / LTX-Video; gratuito, GPU NVIDIA ≥ 8 GB) e **Veo via Gemini API** (pago, **exceção explícita ao orçamento zero**). Ambos desligados por padrão (namespace `video_gen`) | Por cena (`visual_source = ai_video`). O Veo mostra o custo estimado, pede confirmação e tem teto mensal. Sem provedor, cai para stock ou imagem |
| Trilhas e fontes | Biblioteca do projeto (upload) | Licença registrada por asset |
| Thumbnails | Pillow + templates por camadas | 3 variantes |

**Storyboard (F1):** antes do render, a produção mostra uma prévia estática: pôster de cada cena (frame do clipe ou imagem), texto da legenda e o áudio da narração tocando sincronizado no navegador. Trocar um clipe aqui custa zero render. Há um portão opcional "aprovar storyboard".

**Edição por cena:** trocar termo, resultado ou clipe próprio → re-render só do segmento e das junções vizinhas.

**Editor de timeline (F3):** a timeline gerada vira um documento editável (`timeline_drafts`). Aparar, dividir, mover, textos, transições e áudio usam as regras de §4.4: hash independente de posição e transições em segmentos de junção. A prévia usa proxies de baixa resolução e o mesmo documento do render final. **Renderizar trecho** gera uma prévia fiel de até 10 s, com o mesmo compilador do render final. Clipes em loop entram no laço na posição da cena (o trecho e o final leem os mesmos quadros); legendas e o zoom do Ken Burns continuam de onde o trecho começa; uma transição que cruza a borda faz o trecho ser montado com margem de 2× a duração da junção e cortado de volta com precisão de quadro (o áudio sai exato no intervalo pedido); o MP4 do trecho anterior é apagado ao ficar pronto. Ao regenerar roteiro ou narração, as edições manuais são reaplicadas (*rebase*) e os conflitos são sinalizados. O `GET` da timeline só lê: mostra o *rebase* calculado em memória (com a versão que ele vai ter) e a primeira escrita o grava (ADR-019). Cena travada (`scenes.locked`, F3-T03) nunca é substituída por uma reescrita: só casa com ela mesma intacta (mesmo `content_hash`); se voltou mudada, as edições dela viram o conflito `scene_locked_changed` (com a cena), sem ir para outra cena nem sumir. As operações do editor são `trim`, `split`, `move`, `delete`, `add_text`, `edit_text` (troca texto e/ou estilo no lugar), `set_transition`, `set_volume` e `set_audio`; o desfazer guarda só o delta de cada operação. Os tipos de transição oferecidos vêm de `GET /api/v1/render/transitions`, que lê `ffmpeg -h filter=xfade` do FFmpeg fixado.

**Áudio e render final do editor (ADR-019):** aparar, excluir, mover e dividir não são bloqueados. O áudio mestre é **remontado a partir dos clipes**: cada clipe leva o trecho da narração da sua cena (`scene_offset` avança no aparo de início e na 2ª metade de uma divisão), e as fronteiras são medidas de novo, mantendo vídeo = áudio ± 1 quadro. Transições entre clipes fazem *crossfade* da narração com a duração da transição, sem mudar o total de quadros. Toda mudança do documento (operação, incluindo `set_transition`, desfazer, refazer, restaurar, *rebase*) compara a mixagem derivada com `audio_masters.mix_params` e só então pede o `audio.master`, que lê o rascunho atual quando roda. O render final (`timeline.build` sem `draft_id`, re-render de cena e **Renderizar versão editada**) sai do rascunho atual e grava `timeline_draft_id`; agendar e exportar recusam enquanto há edição sem render. O Short tem rascunho próprio (`?variant=short_9x16`).

**Cortes verticais:** roteiro de Short derivado; reenquadramento por *crop* inteligente ou fundo desfocado.

### 5.3 Níveis de automação (por projeto)

| Nível | Portões humanos | Uso |
|---|---|---|
| 0, Manual | Cada passo | Ajuste inicial do canal |
| 1, Assistido (**padrão**) | Pauta + vídeo final | Fluxo da spec original |
| 2, Supervisionado | Só o vídeo final | Canal maduro |
| 3, Piloto automático | Nenhum | **Desaconselhado** |

O storyboard e o roteiro são portões opcionais em qualquer nível.

### 5.4 SEO, engajamento e monetização

- **Palavras-chave e tendências:** fontes plugáveis; `search.list` (100 unidades) com parcimônia.
- **Horários:** padrões do nicho (12h–15h e 18h–21h) até haver 4 semanas de dados próprios.
- **Ganchos e CTAs:** biblioteca com desempenho medido por retenção.
- **Monetização:** plano por estágio, calculado a partir do analytics (inscritos e horas assistidas). Inclui biblioteca de links de afiliado com aviso.
- **Painel de receita** (ADR-017): consolida entradas em `revenue_entries` a partir de três fontes:
  - **YouTube Analytics API** (`estimatedRevenue`, `estimatedAdRevenue`, `cpm`, `playbackBasedCpm`, `monetizedPlaybacks` etc.) com o escopo `yt-analytics-monetary.readonly`, só para canais do YPP. A documentação do Google é contraditória sobre o acesso em relatórios de canal, então isso **depende do spike F4-T09**;
  - **CSV exportado do YouTube Studio**, sempre disponível;
  - **lançamentos manuais** (afiliados, patrocínios, produtos).

  Calcula RPM e a margem frente aos custos (`usage_records`). Valores do YouTube são estimativas revisadas nos dias seguintes; o coletor regrava os últimos 3 dias.
- **Conformidade:**
  - **mínimo desde a F1**, antes do primeiro upload: `status.containsSyntheticMedia` quando aplicável, disclaimer do nicho, atribuição de mídia de stock na descrição e `selfDeclaredMadeForKids`;
  - **completa na F3:** licenças de trilha, originalidade/YPP, afiliados.
- **Comentários:** varredura a cada 2 h; rascunho por IA; envio só com aprovação; temas de risco nunca recebem resposta automática.

### 5.5 Distribuição omnichannel (ADR-013, ADR-014)

**Regra geral: upload direto do arquivo local** (resumable ou em partes). Uma URL pública temporária é só *fallback*.

| Plataforma | Upload | OAuth | Agendamento nativo | Restrições críticas (verificar na implantação) |
|---|---|---|---|---|
| YouTube / Shorts | Resumable (`videos.insert`) | Loopback (cliente "Desktop app"), PKCE | **Sim** (`publishAt`, exige `private`) | Cota de 10.000 unidades/dia por projeto do Google Cloud (`videos.insert` ≈ 1.600). **Projetos sem auditoria: vídeos travados como privados**, então a auditoria é pedida na F0 (§5.6). Escopos da conexão inicial: `youtube.upload`, `youtube.force-ssl` (comentários) e `yt-analytics.readonly`. O escopo de receita `yt-analytics-monetary.readonly` é pedido **só na ativação do painel de receita** (`POST …/revenue/actions/enable`, autorização incremental com `include_granted_scopes=true`; a conexão inicial não o pede) |
| TikTok | **`FILE_UPLOAD`** em partes (`PULL_FROM_URL` exige domínio verificado, então não é usado) | Redirect HTTPS (relay estático, ADR-013) | Não (o agendador publica) | Sem auditoria, só `SELF_ONLY` |
| Instagram Reels | **Upload resumable** (`upload_type=resumable` + `rupload.facebook.com`) | Relay HTTPS | Não | Conta Business/Creator; a doc da Meta cita Facebook Login for Business para resumable, **validar no spike**. Fallback: URL pública temporária |
| Facebook (Página) | Upload resumable de vídeo/reel | Relay HTTPS | Sim | Permissões de Página com app review |
| X | Upload de mídia em partes | Relay HTTPS ou loopback | Não | **Tier gratuito e permissão de upload a verificar em spike** antes de implementar |

- **Cliente OAuth por projeto** opcional (isola cota e risco entre canais).
- **QuotaMeter genérico** (F1, regras do YouTube), generalizado por plataforma na F5, com reagendamento automático quando a cota acaba.
  - **Cota do YouTube é da instalação (decisão de 25/11/2026, F5-T22):** o limite de 10.000 unidades/dia pertence ao projeto do Google Cloud (o cliente OAuth), compartilhado por todos os canais que usam o mesmo cliente. A tela Publicações mostra o uso agregado da instalação, inclusive o de outros projetos; isso é o comportamento correto, e não um vazamento. Com um cliente OAuth próprio por projeto o número passa a ser exato por projeto; sem ele, a contagem é conservadora (conta a mais, nunca a menos). TikTok, Instagram e Facebook têm cota **por conta**, isolada por projeto.
- **URL pública temporária (fallback):** túnel efêmero que expõe **um único arquivo**, com token aleatório na URL e encerramento após o download ou após 15 min. Na F6, URL pré-assinada do S3.

### 5.6 Pré-requisitos do YouTube (trilha externa, a partir da F0)

1. Projeto no Google Cloud com YouTube Data API v3 e YouTube Analytics API.
2. Tela de consentimento OAuth publicada **"Em produção"**: no modo "Teste", os refresh tokens expiram em 7 dias. Sem verificação do Google, aparece o aviso de app não verificado e o limite é de 100 usuários, o que basta para uso pessoal.
3. Site estático gratuito (GitHub Pages) com descrição do app, **política de privacidade** e termos.
4. **Formulário de auditoria da YouTube API enviado cedo**, na F0, com descrição de uso e capturas. O screencast do fluxo real é enviado quando a F1 funcionar.
5. Até a aprovação: upload via API fica privado, e a produção pode ser **exportada** (MP4 + thumbnail + metadados) para publicação manual pelo YouTube Studio.

---

## 6. Segurança e governança (ADR-007, ADR-012)

- **Visões globais da API** (decisão): `/api/v1/jobs`, `/rate-buckets`, `/audit-logs` e `/events` não exigem projeto. A fila e a auditoria são do sistema (a tela `/queue` é global) e a instalação tem um único usuário, então `project_id` é só filtro opcional. Todo dado de domínio de um projeto continua exclusivamente em `/api/v1/projects/{id}/…`.
- **Usuário local único, com login opcional** (ADR-012):
  - **padrão: login desligado**, e o app abre direto. Não há contas múltiplas nem papéis; quem usa o Windows é o dono;
  - em Configurações › Segurança dá para **ligar o login**: senha local (argon2id), sessão por cookie `HttpOnly; SameSite=Strict` amarrada ao token da instância, bloqueio após N minutos de inatividade (padrão 30) e limite de tentativas com espera progressiva;
  - ao ligar, o app gera um **código de recuperação** (mostrado uma vez). Senha esquecida: o código ou `Auto-Channel.exe --reset-login`, executado pelo próprio usuário do Windows, desliga o login;
  - o login é **controle de acesso, não criptografia**: a KEK continua no `safeStorage`, então trocar ou esquecer a senha não perde credenciais;
  - **botão Sair** sempre presente: com login ligado, oferece **Encerrar sessão** (volta à tela de login) e **Sair do Auto-Channel** (encerra o app e o processo em segundo plano, não só minimiza para a bandeja). Com login desligado, só a segunda opção;
  - no painel online da F6, o login é **obrigatório** e não pode ser desligado.
- **Proteção da API local** (desktop e dev):
  - bind **somente em `127.0.0.1`**, em porta aleatória (desktop) ou fixa (dev);
  - **token por instância** gerado a cada início. O Electron o injeta como cookie `HttpOnly; SameSite=Strict` na sessão da janela; no dev, aparece no log de inicialização;
  - **allowlist de `Host`** (`127.0.0.1:<porta>`, `localhost:<porta>`), contra DNS rebinding;
  - **validação de `Origin`** em métodos mutáveis e no SSE, contra CSRF de sites abertos no navegador;
  - **sem CORS**, cabeçalhos `X-Content-Type-Options`, `Referrer-Policy: no-referrer` e CSP na SPA;
  - endpoints de agentes (`/agents/*`) desligados fora do perfil `hybrid`.
- **Credenciais:** AES-256-GCM em envelope. A KEK vem do `safeStorage` do Electron (DPAPI do usuário) no desktop, do env no dev e do SSM na F6. A UI mostra só `last4`.
- **Instalação por usuário do Windows:** dados, banco e KEK pertencem ao usuário. Outro usuário do mesmo PC tem sua própria instalação e seus próprios dados (ADR-011).
- **OAuth:** `state` + PKCE, escopos mínimos, redirect exato (ADR-013).
- **Webhooks de saída** assinados com HMAC-SHA256.
- **Auditoria** (`audit_logs`, inclusive exclusões físicas de projeto e produção; UI-UX §6.1), **limites de gasto** (`budgets`, ação padrão `block_paid`) e **uso responsável** (sem engajamento artificial).

---

## 6.1 Manual do usuário (ADR-018)

- **Fonte única:** Markdown em português em `docs/manual/` (um arquivo por capítulo, com front matter `id`, `title`, `route`, `order`), versionado junto com o código.
- **Dentro do app:** o build copia o manual para a SPA. A rota `/help` renderiza os capítulos com sumário, **busca offline** (índice gerado no build) e capturas de tela. Funciona sem internet e no tema claro e escuro.
- **Ajuda contextual:** cada tela tem um botão `?` que abre um painel lateral no capítulo da `route` correspondente, sem sair da tela. Tooltips curtos explicam campos de Configurações.
- **Primeiros passos:** um tour opcional de primeiro uso (pode ser refeito em Ajuda › Tour) e um checklist "Primeiro vídeo" ligado ao onboarding.
- **Atualização:** a DoD exige atualizar o capítulo afetado sempre que uma tarefa muda comportamento visível; `scripts/check_docs.py` verifica se toda rota do sitemap tem capítulo.
- O mesmo Markdown pode ser publicado no site estático (F0-T23) como manual online.

## 7. Observabilidade

- Logs JSON (`structlog`) com `project_id`, `production_id` e `job_id`, com rotação em `%APPDATA%/Auto-Channel/logs`.
- Tela de Fila: jobs, tentativas, erros, buckets de rate limit e cotas.
- `/healthz` e `/readyz` (banco, storage, FFmpeg, espaço em disco).
- Diagnóstico e reparo (`--repair` e tela Sobre).

---

## 8. Topologias de implantação

### 8.1 Desktop (Electron), instalação principal

```
Auto-Channel (Electron, instalação por usuário, sem admin)
  ├── main process   → inicia e supervisiona o processo Python; bandeja; auto-início opcional;
  │                    gera o token por instância e o injeta como cookie na sessão
  ├── sidecar        → processo único (API + worker + agendador + render inline), 127.0.0.1:<porta aleatória>
  ├── SQLite WAL     → %APPDATA%/Auto-Channel/data/autochannel.db
  ├── FFmpeg         → binário do ffmpeg.lock (GPL, executável separado, ADR-015)
  └── renderer       → SPA React servida pelo sidecar
Storage: %APPDATA%/Auto-Channel/storage (políticas de §4.7)
```

**Ciclo de vida da instalação** (NSIS do electron-builder com script customizado; ADR-011):

| Ação | Como é acionada | O que faz | Dados do usuário |
|---|---|---|---|
| Instalar | `Auto-Channel-Setup-X.Y.Z.exe` | Licença, pasta, instalação por usuário | Criados na 1ª execução |
| Atualizar | electron-updater ou novo instalador | Substitui binários; migrações na subida | Preservados |
| Componentes | **Dentro do app** (Configurações › Sistema): atalho, auto-início, vozes Piper | Liga e desliga sem reinstalar | Preservados |
| Reparar | Instalador em modo manutenção, "Modificar" no Windows ou tela Sobre | Reinstala os arquivos da mesma versão e executa `Auto-Channel.exe --repair`: `PRAGMA integrity_check`, migrações, locks, atalhos e auto-início, caches | **Preservados** |
| Desinstalar | "Aplicativos instalados" ou modo manutenção | Para processos, faz checkpoint do WAL, remove binários, atalhos e registro | Mantidos por padrão; "remover tudo" oferece backup antes |

### 8.2 Desenvolvimento (Docker Compose)

```
docker compose --profile local up -d
  ├── app        (processo único: API + worker + agendador + render inline; FFmpeg do ffmpeg.lock)
  └── frontend   (Vite dev server)
Banco: ./data/autochannel.db (SQLite WAL) | Storage: ./data/storage | URL: http://127.0.0.1:8080
OAuth Google em dev: redirect http://127.0.0.1:8080/api/v1/oauth/google/callback (porta publicada)
```

### 8.3 Híbrido (F6 opcional)

```
Internet ──HTTPS──> EC2 t3.micro (standard) ── Caddy ── processo Auto-Channel (SQLite no EBS)
                         │                                   │
                         ├── Litestream ──> S3 (backup)      ├──> S3 (insumos/saídas, lifecycle)
                         └── (sem RDS, sem NAT)              └──> Lambda render (fora de VPC, callback HMAC)
PC do usuário: app desktop em modo agente ──HTTPS de saída──> API pública
```

---

## 9. Registro de decisões (ADRs)

| ADR | Decisão | Status |
|---|---|---|
| ADR-001 | Python/FastAPI no backend; React/TS no frontend | Aceito |
| ADR-002 | **SQLite (WAL) como banco padrão** em desktop, dev e painel F6; PostgreSQL só como opção futura; SQL portável (§1.3) | Aceito (revisado em 17/11/2026) |
| ADR-003 | Fila própria no banco atrás de `JobQueue`, reserva atômica em transação `IMMEDIATE`, **rate limiting por token bucket** antes das chamadas | Aceito (revisado) |
| ADR-004 | Render: áudio mestre primeiro, segmentos só de vídeo com quadros exatos e normalização rígida, legendas por segmento sem cruzar cenas, transições em segmentos de junção, hash independente de posição | Aceito (revisado) |
| ADR-005 | Render remoto em modelo *pull* via HTTPS; o Lambda é agente efêmero, fora de VPC e sem acesso ao banco | Aceito (revisado) |
| ADR-006 | Sem render pesado em EC2 micro; nuvem só como F6 opcional, com custo zero limitado ao período do Free Tier | Aceito (revisado) |
| ADR-007 | Credenciais em envelope (AES-GCM); KEK no `safeStorage` (desktop), env (dev) ou SSM (F6) | Aceito (revisado) |
| ADR-008 | Portas e adaptadores para todo provedor de IA, mídia e rede social | Aceito |
| ADR-009 | Configuração em camadas; cada namespace declara os escopos aceitos | Aceito |
| ADR-010 | Agendamento nativo da plataforma sempre que existir | Aceito |
| ADR-011 | App desktop Electron como instalação principal; **instalação por usuário**; componentes geridos no app; reparo = reinstalar arquivos + `--repair` | Aceito (revisado) |
| ADR-012 | Usuário local único, sem papéis; **login opcional, desligado por padrão** (controle de acesso, sem criptografar a KEK), obrigatório na F6; botão Sair (encerrar sessão / sair do app); API local protegida por bind em `127.0.0.1`, token por instância, allowlist de Host e validação de Origin | Aceito (revisado) |
| ADR-013 | OAuth: callback loopback tratado pela própria API; relay HTTPS estático (GitHub Pages) para plataformas que exigem HTTPS; escopos do YouTube na conexão e o escopo de receita só na ativação da receita (incremental, ver ADR-017) | Aceito |
| ADR-014 | Publicação por upload direto (resumable ou em partes); URL pública temporária só como fallback | Aceito |
| ADR-015 | FFmpeg: build GPL distribuído como executável separado, com aviso e oferta de fonte, e versão fixada com checksum (`ffmpeg.lock`) em dev, CI e app | Aceito (validar com orientação jurídica, se necessário) |
| ADR-016 | Legendas: alinhamento forçado com faster-whisper como caminho universal; timings nativos do TTS quando existirem | Aceito |
| ADR-017 | Receita: `revenue_entries` com três fontes (YouTube Analytics API se confirmada, CSV do Studio, manual); escopo monetário pedido só na ativação do painel de receita (autorização incremental) | Proposto (aguarda spike F4-T09) |
| ADR-018 | Manual do usuário dentro do app: Markdown versionado em `docs/manual/`, empacotado no app, com busca offline e ajuda contextual por tela | Aceito |
| ADR-019 | Editor de timeline: o áudio mestre é remontado a partir dos clipes (narração cortada e reordenada por cena, fronteiras medidas de novo) e o render final, a aprovação e a publicação usam o rascunho atual | Aceito |

Os ADRs completos ficarão em `docs/adr/NNNN-titulo.md` (0001 a 0019).

---

## 10. Riscos técnicos principais

| Risco | Impacto | Mitigação |
|---|---|---|
| Auditoria da YouTube API demorar ou ser negada | Alto | Pedido na F0; exportação para publicação manual até lá |
| Cota de 10.000 unidades/dia | Médio | Cliente OAuth por projeto; QuotaMeter; evitar `search.list` |
| Edge-TTS deixar de funcionar ou violar termos | Médio | Piper + faster-whisper como caminho completo; Gemini TTS |
| Limites do Gemini free tier | Médio | Token bucket por provedor, fallback, cache |
| Política de conteúdo inautêntico no YPP | Alto | Conformidade, variação de templates, revisão humana |
| Desvio de áudio/vídeo na montagem | Alto | Áudio mestre, grade de quadros, normalização, checagem de duração (§4.4) |
| Licença do FFmpeg (GPL) e das vozes Piper | Médio | ADR-015; vozes só com licença comercial, baixadas sob demanda |
| Disco cheio no desktop | Médio | Retenção por estado, cota, limpeza manual (§4.7) |
| Instalador sem assinatura de código (SmartScreen) | Médio | Assinatura gratuita para open source a solicitar; hash publicado |
| NSIS customizado mais caro que o previsto | Médio | Componentes movidos para o app; manutenção restrita a Reparar e Desinstalar |
| Mudança do Free Tier da AWS | Baixo | F6 opcional; desktop 100% funcional sem nuvem |
