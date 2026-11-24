# ADR-013: OAuth com callback no loopback e relay HTTPS estático

- **Status:** Proposto. A decisão por plataforma (passos 4 e 5) depende de os consoles de TikTok, Meta e X aceitarem o relay; ver "Pendências".
- **Situação:** o desenho e a página do relay estão prontos; falta o resultado dos consoles (ação do usuário, Etapa final).
- **Data:** 24/11/2026

## Contexto

O app é instalado e roda no computador do usuário. O YouTube aceita o callback em loopback (`http://127.0.0.1:<porta>`), e a própria API recebe o retorno. TikTok, Meta e X exigem um `redirect_uri` HTTPS registrado, e nem todos aceitam loopback. Um servidor próprio com HTTPS não é uma opção: o projeto não tem servidor público (ARQUITETURA §1).

## Decisão

Um **relay HTTPS estático** (GitHub Pages, `site/oauth/`) recebe o redirect da plataforma e repassa `code` e `state` ao loopback do app:

```
plataforma → https://<usuario>.github.io/.../oauth/<plataforma>/ → http://127.0.0.1:<porta>/api/v1/oauth/<plataforma>/callback
```

1. **`state` com porta.** O app gera `state = "<porta>.<nonce>"`, com `nonce` aleatório de uso único, gravado no banco (tabela `oauth_states`, consumo atômico, como no YouTube). O relay só usa o que vem antes do ponto.
2. **Destino fixo.** A página só redireciona para `127.0.0.1`, nunca para outro host. A porta precisa ser um inteiro de 1024 a 65535 (regex `^\d{4,5}$`). A plataforma vem de uma lista fixa no JavaScript (`tiktok`, `instagram`, `facebook`, `x`).
3. **Sem armazenamento.** A página não grava nada, não tem analytics, não registra log e usa `Referrer-Policy: no-referrer`. A política de conteúdo (CSP) só permite scripts do próprio site (`script-src 'self'`).
4. **O `code` sozinho não basta.** A troca do código exige o `code_verifier` do PKCE, que só existe no app.
5. **Rotas por plataforma.** Cada `redirect_uri` é exato: `/oauth/tiktok/`, `/oauth/instagram/`, `/oauth/facebook/` e `/oauth/x/`, todas com o mesmo conteúdo, que carrega `relay.js`.

A validação da lógica do relay está em `site/oauth/relay.test.mjs` (`node --test site/oauth/relay.test.mjs`).

## Consequências

- O callback no app é genérico (`GET /api/v1/oauth/{plataforma}/callback`). Ele é isento do token de sessão, e a proteção é o `state` de uso único com a porta conferida.
- Um `state` com porta diferente da porta do servidor é recusado (400), e um `state` já usado também (400).
- Cada plataforma tem o próprio `OAuthFlow` (URL de autorização, troca de código e renovação), atrás de uma porta comum.
- Se uma plataforma não aceitar o relay, ela cai no plano B (passo 5), sem mudar o resto.

## Matriz de regras de redirect (passo 4)

Preenchida pelo usuário, com a data e o link da página do console que confirmou. "Incerto" é resposta válida; nenhuma célula foi preenchida por palpite.

| Plataforma | Aceita `redirect_uri` HTTPS do relay? | Exige domínio verificado? | PKCE obrigatório? | Exige revisão do app para os escopos de publicação? | Tipo de login (Meta) | Resultado e link |
|---|---|---|---|---|---|---|
| TikTok | Pendente | Pendente | Pendente | Pendente (ver auditoria em `docs/guias/conectar-plataformas.md`) | não se aplica | Pendente |
| Meta (Instagram) | Pendente | Pendente | Pendente | Pendente | Pendente: `facebook_login_for_business` ou `business_login_for_instagram` (spike F5-T05) | Pendente |
| Meta (Facebook) | Pendente | Pendente | Pendente | Pendente | Pendente (mesmo login da Meta) | Pendente |
| X | Pendente | não se aplica | Pendente | Escopo `media.write`: pendente | não se aplica | Pendente (spike F5-T08) |

## Decisão por plataforma (passo 5)

Pendente. Para cada plataforma será escolhido **relay** (se o console aceitar o redirect HTTPS) ou **plano B** (dispositivo, código colado manualmente no app, ou adiamento). A decisão altera as tarefas F5-T04, F5-T05, F5-T07 e F5-T09; se alguma plataforma ficar sem caminho, a implementação para e volta ao usuário.

## Pendências

- Registrar os apps nos consoles e preencher a matriz acima (ação do usuário).
- Confirmar os fatos marcados como SPIKE nos publishers antes de liberar a conexão real.
- Revisão do `security-auditor` sobre o relay e o callback genérico.
