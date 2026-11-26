# Documentação técnica: índice

Legenda: ✅ escrito · 📝 planejado (estrutura definida, conteúdo a escrever)

```
docs/
├── README.md                     ✅ Este índice
├── ARQUITETURA.md                ✅ Stack, hospedagem (local x AWS Free Tier), componentes, filas, render, segurança, ADRs
├── UI-UX.md                      ✅ Sitemap, wireframes textuais, fluxos do usuário
├── FRONTEND.md                   ✅ Stack, estrutura de pastas, tokens de design (claro/escuro), componentes, dados, acessibilidade
├── MODELO-DADOS.md               ✅ Entidades, ER (Mermaid), exemplos JSON, retenção
├── PLANO-DESENVOLVIMENTO.md      ✅ Fases F0–F6, backlog (F0-T01…), testes, riscos, DoD, cronograma (índice; o "como" está em plano/)
├── plano/                        ✅ Fichas passo a passo por tarefa (README = regras; F0-* e F1-* = fichas por fase). Para modelos pequenos (Haiku)
├── referencia/                   ✅ Documentos de origem (spec YT-Automator, plano do canal)
├── manual/                       ✅ parcial: capítulos da F0 (primeiros passos, visão geral, projetos, fila, login, configurações, ajuda); exibido no app em /help (ADR-018)
├── guias/
│   ├── instalacao-desktop.md     📝 Instalador Electron, primeira execução, perfil de hardware, atualização
│   ├── ambiente-dev.md           ✅ Requisitos, Docker Compose, primeiro acesso, onboarding
│   ├── implantacao-aws.md        📝 (F6 opcional; criado na F6-T06) OpenTofu, EC2 standard, S3 lifecycle, Lambda, Caddy, custos
│   ├── render-agent.md           ✅ Criar, guardar segredos, rodar como serviço (Windows/Linux), revogar; limitações atuais
│   ├── configuracao.md           📝 Camadas de configuração, variáveis de ambiente, chave mestre
│   └── conectar-plataformas.md   📝 Passo a passo OAuth por rede: Google Cloud/YouTube (incl. auditoria), TikTok, Meta, X
├── referencia-tecnica/
│   ├── api.md                    📝 Convenções REST (/api/v1, paginação, erros RFC 9457), auth, SSE; link para OpenAPI gerado
│   ├── pipeline-e-jobs.md        📝 Tipos de job, payloads, retries, idempotência, máquina de estados
│   ├── timeline-render.md        📝 Especificação da Timeline JSON, compilador FFmpeg, cache por hash
│   ├── provedores.md             📝 Portas (LLM, TTS, mídia, publicação) e como criar um adaptador
│   ├── prompts.md                📝 Catálogo de prompts, variáveis, schemas de saída, guardrails por nicho
│   └── agentes-protocolo.md      📝 Protocolo lease/heartbeat/complete, autenticação, URLs pré-assinadas
├── operacao/
│   ├── runbook.md                📝 Falhas comuns, reprocessar jobs, rotação de chaves, restauração de backup
│   ├── observabilidade.md        📝 Logs, health checks, métricas de uso e custo
│   └── backup.md                 📝 pg_dump, storage, restauração
├── seguranca/
│   ├── modelo-de-ameacas.md      📝 Ativos, superfícies, mitigações
│   └── segredos.md               📝 Criptografia em envelope, KEK, rotação
├── conformidade/
│   └── politicas-plataformas.md  📝 YouTube (YPP, conteúdo inautêntico, divulgação de IA), TikTok, Meta, X; uso responsável
├── adr/
│   └── 0001-…0016.md             📝 Um arquivo por decisão, ADR-001 a ADR-016 (resumo em ARQUITETURA §9)
├── testes.md                     📝 Estratégia: unitário, contrato de adaptadores, integração (SQLite em arquivo, WAL), E2E (Playwright), golden files de render
├── contribuicao.md               📝 Fluxo de branch/commit, padrões de código, como rodar lint/testes
└── glossario.md                  📝 Projeto, Produção, Cena, Segmento, Timeline, Agente, Publicação…
```

## Convenções da documentação

- Escrita em **português do Brasil**. Código, nomes de arquivos, tabelas e enums em **inglês**.
- Diagramas em **Mermaid**, versionados junto com o texto.
- Toda decisão relevante vira um ADR (`docs/adr/NNNN-titulo.md`: Contexto, Decisão, Consequências, Alternativas).
- Fatos sujeitos a mudança externa (limites do Free Tier, cotas e políticas das plataformas) levam **data de verificação** e link para a fonte oficial.
