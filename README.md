<div align="center">

# Auto-Channel

**Esteira automatizada para criar e gerenciar canais *faceless* no YouTube e em redes sociais, com IA e revisão humana.**

Ideação → roteiro → narração → edição/render → thumbnail → SEO → agendamento → publicação omnichannel → comentários → analytics

![status](https://img.shields.io/badge/status-em%20design-orange)
![license](https://img.shields.io/badge/licen%C3%A7a-Apache%202.0-blue)
![python](https://img.shields.io/badge/python-3.12+-3776AB)
![react](https://img.shields.io/badge/react-18-61DAFB)

</div>

> ⚠️ **Projeto em fase de arquitetura.** Este README descreve o produto planejado. As seções marcadas com 🚧 serão preenchidas durante a implementação.

## Sumário

1. [Sobre](#sobre)
2. [Funcionalidades](#funcionalidades)
3. [Arquitetura em resumo](#arquitetura-em-resumo)
4. [Stack](#stack)
5. [Modos de implantação](#modos-de-implantação)
6. [Requisitos](#requisitos)
7. [Início rápido](#início-rápido) 🚧
8. [Configuração](#configuração)
9. [Estrutura do repositório](#estrutura-do-repositório)
10. [Documentação](#documentação)
11. [Roadmap](#roadmap)
12. [Uso responsável e conformidade](#uso-responsável-e-conformidade)
13. [Segurança](#segurança)
14. [Contribuindo](#contribuindo)
15. [Licença e autoria](#licença-e-autoria)

## Sobre

O Auto-Channel gerencia **vários canais isolados (Projetos)**. Cada projeto tem nicho, identidade visual, tom de voz, prompts, credenciais e cotas próprios. O sistema automatiza o máximo possível da produção de vídeos e mantém **portões de aprovação humana** configuráveis, para garantir qualidade e conformidade com as políticas das plataformas.

O projeto evolui o **YT-Automator** (canal "Alimentação & Saúde Mental"). A especificação original está em [`docs/referencia/`](docs/referencia/).

## Funcionalidades

- **Multi-projetos:** canais isolados, cada um com configurações herdadas do global e sobrescritas por projeto.
- **Estratégia e roteiro com IA:** Google Gemini (com fallback compatível com a OpenAI) para ideias, séries, roteiros estruturados, prompts de imagem e vídeo, SEO e análise de retenção. Inclui guardrails por nicho.
- **Produção audiovisual:** TTS com legendas sincronizadas palavra a palavra, B-roll de bancos gratuitos ou de IA, montagem com FFmpeg a partir de uma timeline declarativa, versões 16:9 e 9:16 e re-renderização por cena.
- **Thumbnails:** três variantes por vídeo, geradas por templates do brand kit.
- **SEO, engajamento e monetização:** palavras-chave, horários ideais, ganchos e CTAs, plano de monetização, biblioteca de links de afiliado e checklist de conformidade.
- **Omnichannel:** YouTube/Shorts, TikTok, Instagram Reels, Facebook e X, com metadados adaptados por plataforma e medidor de cota.
- **Comentários:** respostas rascunhadas por IA, com aprovação em 1 clique e bloqueio de temas sensíveis.
- **Interface de produtividade:** esteira Kanban, calendário editorial, fila de jobs em tempo real e **modo claro/escuro**.
- **Receita:** painel de monetização com anúncios do YouTube (via API ou CSV do Studio), afiliados, patrocínios e produtos, e margem frente aos custos.
- **Manual do usuário dentro do app:** ajuda contextual em cada tela (`?`/`F1`), busca offline e tour de primeiro uso.
- **Governança:** credenciais criptografadas, auditoria, orçamento por projeto com freio automático, login opcional (desligado por padrão) e botão Sair.

## Arquitetura em resumo

```
App desktop (Electron)
  └─ SPA React ──token por instância──> processo único em 127.0.0.1
                                          ├─ API FastAPI + SSE
                                          ├─ worker (rate limit por provedor) + agendador
                                          ├─ render FFmpeg (versão fixada)
                                          └─ SQLite WAL (dados + fila) · storage local
Opcional (F6): render no AWS Lambda e painel 24/7 na AWS
```

Detalhes completos em [`docs/ARQUITETURA.md`](docs/ARQUITETURA.md).

## Stack

| Camada | Tecnologias |
|---|---|
| Backend | Python 3.12, FastAPI, SQLAlchemy 2 + Alembic, Pydantic v2, APScheduler |
| Mídia | FFmpeg, Pillow, faster-whisper (alinhamento), Edge-TTS / Gemini TTS / ElevenLabs / Piper |
| IA | Google Gemini API; fallback compatível com a OpenAI |
| Banco | SQLite em modo WAL (dados + fila de jobs) |
| Desktop | Electron, electron-builder (NSIS por usuário), electron-updater |
| Frontend | React 18, Vite, TypeScript, Tailwind CSS, shadcn/ui, TanStack Query, dnd-kit |
| Infra | Docker Compose; AWS (EC2, RDS, S3, Lambda) via OpenTofu/Terraform |

## Modos de implantação

| Modo | Para quem | Resumo |
|---|---|---|
| **Desktop (Electron)**, instalação principal | Uso individual, custo zero | Instalador completo para Windows, sem admin (instalar, **reparar** e **desinstalar** mantendo ou removendo os dados); backend, SQLite e FFmpeg no próprio app; perfil leve para hardware modesto |
| **Desenvolvimento** | Quem contribui com código | Docker Compose |
| **Híbrido** (opcional, futuro) | Operação 24/7 com TikTok/IG/X | Painel na AWS Free Tier; render no PC (agente) ou em AWS Lambda |

A análise de prós e contras e o orçamento do Free Tier estão em [`docs/ARQUITETURA.md` §2](docs/ARQUITETURA.md#2-local-x-online-análise-de-hospedagem).

## Requisitos

- Docker 24+ e Docker Compose v2
- 8 GB de RAM e 4 núcleos recomendados para renderizar localmente (GPU NVIDIA/Intel/AMD opcional)
- Chave da Google Gemini API
- Projeto no Google Cloud com YouTube Data API v3 habilitada e cliente OAuth
- (Opcional) Pexels/Pixabay, ElevenLabs, apps de desenvolvedor TikTok/Meta/X

## Início rápido

Primeiro uso, no seu computador (a API só escuta em `127.0.0.1`):

```bash
git clone <repo> auto-channel && cd auto-channel
cp .env.example .env
```

Gere a chave mestra do cofre (ela cifra as chaves de API que você salva) e cole em `APP_MASTER_KEY` no `.env`. Sem ela, o app abre, mas não consegue guardar chaves:

```bash
python -c "import secrets,base64; print(base64.b64encode(secrets.token_bytes(32)).decode())"
```

Com Docker:

```bash
docker compose --profile local up -d
```

Sem Docker (backend e frontend em dois terminais):

```bash
cd backend && uv sync && uv run autochannel serve   # aplica as migrações sozinho
cd frontend && pnpm install && pnpm dev
```

Abra <http://127.0.0.1:5173>. Com `DEPLOY_PROFILE=dev`, o token da instância aparece no log do backend e a tela pede para colá-lo. Depois, siga o assistente de primeiros passos.

Para ver a tela de uso e o freio de orçamento com dados de teste: `uv run autochannel seed-dev` (só no perfil `dev`; tudo fica rotulado como FAKE).

## Configuração

- **Variáveis de ambiente (`.env`):** apenas infraestrutura (`DATABASE_URL`, `APP_MASTER_KEY`, `STORAGE_BACKEND`, `DEPLOY_PROFILE`, `RENDER_BACKENDS`).
- **Tudo o mais** (chaves de API, modelos, vozes, templates, prompts, webhooks, conexões sociais) é configurado na **interface**, em *Configurações Globais* e *Configurações do Projeto*, e guardado criptografado no banco.

Ver `docs/guias/configuracao.md` 🚧.

## Estrutura do repositório

```
auto-channel/
├── backend/                 # API, workers, pipeline, adaptadores, render agent (Python)
│   ├── src/autochannel/
│   ├── migrations/
│   └── tests/
├── frontend/                # SPA React + Vite + TypeScript
├── desktop/                 # App Electron (main process, empacotamento, auto-update)
├── infra/
│   ├── docker/              # Dockerfiles e compose
│   ├── aws/                 # OpenTofu/Terraform
│   └── lambda-render/       # Imagem de render serverless
├── docs/                    # Documentação técnica
├── LICENSE
├── NOTICE
└── README.md
```

## Documentação

| Documento | Conteúdo |
|---|---|
| [Arquitetura](docs/ARQUITETURA.md) | Stack, hospedagem, componentes, filas, render, segurança, ADRs |
| [UI/UX](docs/UI-UX.md) | Sitemap, wireframes, fluxos |
| [Frontend](docs/FRONTEND.md) | Stack, estrutura, tokens de design, componentes, acessibilidade |
| [Modelo de dados](docs/MODELO-DADOS.md) | Entidades, ER, JSON de exemplo |
| [Índice completo](docs/README.md) | Toda a documentação planejada |

## Roadmap

- [ ] **F0, Fundação:** monorepo, Docker Compose, CI, auth, projetos, configurações em camadas, credenciais criptografadas
- [ ] **F1, MVP YouTube (local):** ideias → roteiro → TTS → B-roll → render 16:9 → thumbnail → SEO → aprovação → upload com `publishAt`
- [ ] **F2, App desktop:** Electron com backend embutido, SQLite, FFmpeg, bandeja e instalador Windows com reparo e desinstalação
- [ ] **F3, Produção avançada:** 9:16/Shorts, re-render por cena, calendário, comentários
- [ ] **F4, Inteligência:** analytics, insights de retenção, estratégia de SEO e monetização
- [ ] **F5, Omnichannel:** TikTok, Instagram, Facebook, X
- [ ] **F6, Nuvem (opcional):** render no AWS Lambda + painel 24/7 na AWS Free Tier

Plano detalhado: [`docs/PLANO-DESENVOLVIMENTO.md`](docs/PLANO-DESENVOLVIMENTO.md).

## Uso responsável e conformidade

Automação não dispensa responsabilidade editorial. O Auto-Channel:

- mantém revisão humana por padrão antes de publicar;
- aplica guardrails por nicho (ex.: saúde: sem promessas de cura, com disclaimer);
- facilita a **divulgação de conteúdo sintético** exigida pelas plataformas;
- registra a licença e a atribuição de cada mídia usada;
- **não** oferece recursos para inflar métricas (engajamento falso, contas falsas, spam).

O operador de cada canal deve cumprir os termos e políticas de cada plataforma (ex.: políticas de monetização do YouTube sobre conteúdo inautêntico ou repetitivo) e as leis aplicáveis.

**Site do projeto:** [página inicial](https://jherodek.github.io/auto-channel/) · [política de privacidade](https://jherodek.github.io/auto-channel/privacy.html) · [termos de uso](https://jherodek.github.io/auto-channel/terms.html)

## Segurança

Não abra issues públicas para vulnerabilidades. Envie um relato para **jmarcuss@gmail.com**. Segredos nunca devem ser commitados. Use o `.env` (fora do git) e as Configurações da interface.

## Contribuindo

🚧 Guia em `docs/contribuicao.md`. Em resumo: Conventional Commits, PRs pequenos, `ruff` + `mypy` + `pytest` e `eslint` + `vitest` passando.

## Licença e autoria

Copyright © 2026 **jherodek** (<jmarcuss@gmail.com>).

Licenciado sob a **Apache License, Version 2.0**. Veja [`LICENSE`](LICENSE) e [`NOTICE`](NOTICE).
Você não pode usar este projeto exceto em conformidade com a Licença. Salvo exigência legal ou acordo por escrito, o software é distribuído "COMO ESTÁ", SEM GARANTIAS OU CONDIÇÕES DE QUALQUER TIPO.
