## Especificação Técnica: YT-Automator (Alimentação & Saúde Mental)

### 1. Visão Geral do Projeto
Desenvolver uma aplicação web full-stack para automatizar o ciclo completo de criação, edição, aprovação humana (*Human-in-the-Loop*), publicação e gestão de comentários de um canal do YouTube sobre **Alimentação e Saúde Mental** (nicho principal: *Gut-Brain Axis* / Eixo Intestino-Mente).

#### Premissas de Arquitetura
- **Inteligência Artificial (Nuvem/Externa):** Toda a inteligência textual, roteirização, SEO e moderação será delegada a APIs externas compatíveis com o padrão OpenAI SDK:
  - **Provedor Principal:** Google Gemini API (Plano Gratuito - `gemini-2.5-flash`).
  - **Provedor de Fallback:** Kilo Gateway (`kilo-auto/free` via `https://kilo.ai`).
- **Processamento de Mídia (Local):** A máquina local executará apenas o backend, o banco de dados e a renderização/edição de vídeo e áudio.
- **Controle de Qualidade:** Nenhum vídeo, planejamento ou resposta de comentário será publicado automaticamente sem a aprovação explícita do usuário na interface web.

### 2. Stack Tecnológica
#### Backend & Orquestração
- **Linguagem:** Python 3.12+
- **Framework Web:** FastAPI + Uvicorn
- **Banco de Dados:** SQLite com SQLAlchemy (ORM) e Pydantic para validação de schemas.
- **Agendamento de Tarefas:** APScheduler (para publicação em horários nobres e varredura de comentários).
- **Cliente LLM:** Biblioteca oficial `openai` apontando para os endpoints externos (Gemini e Kilo).

#### Motor de Edição e Mídia (Integrado no Backend)
- **Narração (TTS) & Legendas:** `edge-tts` (voz neural em PT-BR + extração de timestamps de palavras/frases).
- **Visuais (B-Roll):** Integração com API gratuita do Pexels (busca de vídeos verticais e horizontais por palavras-chave).
- **Edição de Vídeo:** `moviepy` + `FFmpeg` (cortes, efeito Ken Burns/zoom, mixagem de áudio com *ducking* de trilha sonora e queima de legendas dinâmicas).
- **Gerador de Thumbnails:** `Pillow (PIL)` (aplica filtro de contraste sobre frame chave + tipografia sans-serif limpa na paleta verde/azul).

#### Integração YouTube
- **SDK:** `google-api-python-client`, `google-auth-oauthlib`.
- **Escopos:** `youtube.upload`, `youtube.force-ssl` (comentários), `yt-analytics.readonly`.

#### Frontend (Estúdio de Aprovação)
- **Framework:** React (Vite) + Tailwind CSS + Lucide Icons.
- **Comunicação:** Axios.

### 3. Estrutura de Diretórios Esperada
```text
yt-automator/
├── backend/
│   ├── app/
│   │   ├── main.py                 # Inicialização FastAPI, CORS e rotas
│   │   ├── config.py               # Carregamento de variáveis (.env)
│   │   ├── database.py             # Sessão SQLite e modelos ORM
│   │   ├── schemas.py              # Contratos Pydantic (Roteiro JSON, Cenas, API)
│   │   ├── services/
│   │   │   ├── llm_service.py      # Cliente Gemini + Fallback Kilo Gateway
│   │   │   ├── media_service.py    # Edge-TTS + Busca B-Roll Pexels
│   │   │   ├── video_editor.py     # Montagem FFmpeg/MoviePy + Thumbnail PIL
│   │   │   └── youtube_service.py  # Upload OAuth, Comments e Analytics
│   │   └── workers/
│   │       └── scheduler.py        # Jobs: publicar agendados e buscar comentários
│   ├── assets/
│   │   ├── fonts/                  # Fontes .ttf para legendas e thumbnails
│   │   └── music/                  # Trilhas sonoras calmas livre de direitos (.mp3)
│   ├── storage/                    # Saída de áudios, clipes, thumbnails e MP4 finais
│   ├── client_secrets.json         # Credenciais OAuth Google Cloud
│   ├── .env                        # Chaves API (GEMINI_API_KEY, KILO_API_KEY, PEXELS_API_KEY)
│   └── requirements.txt
└── frontend/
    ├── src/
    │   ├── components/
    │   │   ├── Sidebar.jsx
    │   │   ├── PlanManager.jsx     # Aba 1: Gerar e aprovar pautas/séries
    │   │   ├── VideoStudio.jsx     # Aba 2: Player preview + editor por cena + aprovação
    │   │   ├── CommentQueue.jsx    # Aba 3: Moderação de comentários e respostas IA
    │   │   └── AnalyticsPanel.jsx  # Aba 4: Métricas (CTR, Retenção, Inscritos)
    │   ├── services/api.js
    │   └── App.jsx
    └── package.json
```

### 4. Regras de Negócio e Fluxo de Estados
#### 4.1. Máquina de Estados do Vídeo (`VideoProject.status`)
1. `IDEIA_GERADA`: Pauta criada pela IA aguardando aprovação do tema.
2. `IDEIA_APROVADA`: Tema aprovado; liberado para gerar roteiro e renderizar vídeo.
3. `RENDERIZANDO`: Em processamento pelo pipeline (LLM -> TTS -> Pexels -> FFmpeg).
4. `AGUARDANDO_APROVACAO`: Vídeo MP4 (16:9 e 9:16) e thumbnail prontos para revisão humana.
5. `AGENDADO`: Aprovado pelo usuário com data/hora definida (janelas padrão: `12:00-15:00` ou `18:00-21:00`).
6. `PUBLICADO`: Enviado com sucesso via YouTube Data API (`videos.insert`).

#### 4.2. Estrutura Padrão do Roteiro (Output JSON da IA)
- **Guardrail Obrigatório:** O prompt de sistema da IA deve exigir linguagem educativa, proibir promessas de "cura" médica e incluir automaticamente um breve aviso (*disclaimer*) informando que o conteúdo não substitui acompanhamento médico ou nutricional.
- **Divisão Temporal:**
  - `gancho` (0-5s): Pergunta ou problema de alta retenção.
  - `resumo` (5-30s): O que será aprendido no vídeo.
  - `desenvolvimento` (30-90s): Lista de cenas (5 a 8s cada) contendo `texto_narracao`, `termo_busca_pexels_en` (em inglês para melhor resultado na API) e `texto_legenda`.
  - `cta` (90-120s): Chamada para ação (inscrição/comentário).
- **Metadados SEO:** `titulo_otimizado`, `descricao_seo` (150-200 palavras), `tags` (5-10 palavras-chave) e `texto_thumbnail` (máx. 4 palavras de alto impacto).

#### 4.3. Especificações do Editor de Vídeo Integrado (`video_editor.py`)
- **Dual-Render:** A partir do mesmo roteiro/áudio, gerar:
  - Versão Principal (`1920x1080` - 16:9) para o canal.
  - Versão Corte (`1080x1920` - 9:16, até 59s) para YouTube Shorts / Reels / TikTok.
- **Edição por Cena (Re-renderização Parcial):** Na interface `VideoStudio.jsx`, o usuário deve visualizar a lista de cenas do vídeo. Se não gostar do vídeo de fundo de uma cena específica, poderá alterar a palavra‑chave de busca ou fazer upload de um clipe próprio e clicar em **"Re-renderizar Vídeo"** sem precisar gerar o roteiro ou o áudio novamente.

#### 4.4. Automação de Engajamento (`CommentQueue`)
- Worker roda a cada 2 horas buscando comentários não respondidos (`comments.list`).
- Envia o comentário + título do vídeo para o `llm_service.py` gerar uma resposta curta, amigável e segura.
- Exibe na interface para aprovação com 1 clique antes de disparar `comments.insert`.

### 5. Instruções para Geração do Código
1. Criar o `requirements.txt` e o arquivo `.env.example`.
2. Implementar `database.py` e `schemas.py` com foco na estrutura modular de cenas editáveis.
3. Implementar `llm_service.py` com tratamento de erro (`try/except`) para alternar automaticamente entre `gemini-2.5-flash` e `kilo-auto/free` forçando resposta em JSON.
4. Implementar `media_service.py` e `video_editor.py` garantindo que o código funcione de forma assíncrona (`BackgroundTasks` do FastAPI) para não travar a interface durante a renderização.
5. Implementar `youtube_service.py` e `scheduler.py`.
6. Criar o frontend em React com foco em produtividade: visualização clara dos status, player HTML5 integrado, formulário de edição de metadados SEO e painel de troca rápida de mídia por cena.
