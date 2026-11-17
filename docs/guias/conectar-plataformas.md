# Conectar plataformas

> **Etapa final do plano.** Tudo o que está aqui usa contas reais e fica para depois do uso local. Até lá, o app funciona com dados de teste (`autochannel seed-dev`) e a publicação no YouTube é exportada para envio manual.

> Guia de preparação. Os passos de console abaixo foram redigidos a partir do plano, **sem verificar a interface atual**. Antes de cada passo, confirme o nome e a posição das telas no console. Verificado em: [PREENCHER]

## YouTube / Google Cloud

Quem executa: o usuário, na própria conta Google. O executor não acessa contas nem envia formulários.

1. Crie um projeto no Google Cloud (nome sugerido: `auto-channel`). Console: <https://console.cloud.google.com/>
2. Ative a **YouTube Data API v3** e a **YouTube Analytics API** (em APIs e serviços › Biblioteca).
3. Configure a **tela de consentimento OAuth**: tipo externo, nome do app, e-mail de suporte, o link da política de privacidade e o dos termos (site do projeto, F0-T23), e o domínio autorizado.
4. Escopos: `youtube.upload`, `youtube.force-ssl`, `yt-analytics.readonly` e `yt-analytics-monetary.readonly`.
5. **Publique o app ("Em produção")**. Em modo Teste, o refresh token expira em 7 dias.
6. Crie a credencial **ID do cliente OAuth** do tipo **Aplicativo para computador (Desktop app)** e baixe o JSON. **Não versione esse arquivo.** O app guarda `client_id` e `client_secret` cifrados (F1-T23).

Links das políticas (preencher após publicar o site, F0-T23): política de privacidade [PREENCHER] · termos [PREENCHER].

## Auditoria da YouTube API

Respostas prontas para o formulário, em português e em inglês (o formulário está em inglês). Campos marcados com `[PREENCHER]` são do usuário. **Nunca** cole segredos aqui.

**Finalidade do app.** O Auto-Channel é uma ferramenta de produção e publicação de vídeos para os canais do próprio usuário, com revisão humana antes de cada publicação.

**Finalidade do app (en).** Auto-Channel is a production and publishing tool for videos on the user's own channels, with human review before each upload.

**Escopos e necessidade.**
- `youtube.upload`: enviar e agendar os vídeos aprovados pelo usuário.
- `youtube.force-ssl`: publicar e atualizar metadados (título, descrição, thumbnail).
- `yt-analytics.readonly`: ler métricas do canal para o painel de análises.
- `yt-analytics-monetary.readonly`: ler dados de receita para o painel de receita, sem alterá-los.

**Armazenamento.** Os dados ficam no computador do usuário. Os tokens são cifrados localmente (AES-256-GCM). Nenhum servidor do projeto recebe esses dados.

**Revogação.** O usuário revoga o acesso em <https://security.google.com/settings/security/permissions>.

**Sem engajamento artificial.** O aplicativo não cria visualizações, curtidas, comentários nem inscrições falsas.

**Dados de contato e do projeto.** E-mail: [PREENCHER] · ID do projeto no Google Cloud: [PREENCHER].

**Anexos a preparar.**
- URL do site, política de privacidade e termos (F0-T23): [PREENCHER]
- Capturas de tela ou mockups das telas de conexão e publicação (`docs/UI-UX.md`).
- Screencast do fluxo real, depois da F1-T24a (F1-T30).

**Envio.** Enviado em: [PREENCHER] (AAAA-MM-DD).
