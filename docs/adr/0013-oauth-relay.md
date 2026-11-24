# ADR-013 (detalhe): relay OAuth HTTPS para o loopback

Detalha a decisão ADR-013 de `docs/ARQUITETURA.md` §9. Status: **Proposto**; a decisão por plataforma
depende do spike das contas reais (F5-T03, passos 4 e 5).

## Problema

TikTok, Meta (Instagram e Facebook) e X exigem `redirect_uri` HTTPS registrado. O app escuta em
`http://127.0.0.1:<porta>`, que não serve em todos os consoles. Um relay HTTPS estático leva o
redirect da plataforma até o loopback do app, sem servidor e sem guardar nada.

## Fluxo

1. O app gera `state = "<porta>.<nonce>"`, com a porta do loopback onde está escutando, e o PKCE.
2. A plataforma redireciona para `https://<usuario>.github.io/<repo>/oauth/<plataforma>/`
   com `code` e `state`.
3. A página `site/oauth/<plataforma>/` lê `state`, extrai a porta, valida e redireciona com
   `location.replace` para `http://127.0.0.1:<porta>/api/v1/oauth/<plataforma>/callback?code=…&state=…`.
4. O callback do app confere o `state` (porta igual à do servidor, uso único) e o `code_verifier`
   PKCE, que fica só no app. O `code` sozinho não troca por token.

## Regras da página do relay

- Plataforma e caminho vêm de uma **lista fixa** no JavaScript: `tiktok`, `instagram`, `facebook`, `x`.
- A porta precisa ser inteiro de 4 a 5 dígitos, entre 1024 e 65535.
- O destino é **sempre** `127.0.0.1`. Nenhum outro host é aceito.
- Sem logs, sem analytics e sem armazenamento (nada de `localStorage`, nada de cookie).
- `Referrer-Policy: no-referrer` (meta `referrer`) e CSP `default-src 'none'; script-src 'self'`.
  O script fica em arquivo próprio (`relay.js`), e não inline, para a CSP ficar estrita.

## Riscos e mitigações

| Risco | Mitigação |
|---|---|
| Redirecionar para porta arbitrária | Só `127.0.0.1`, porta validada, e o callback confere o `state` contra a porta do servidor |
| `code` interceptado | Inútil sem o `code_verifier` PKCE, que não sai do app |
| `state` reutilizado | Uso único no app (T03, passo 3) |
| Vazamento por referrer ou log | `no-referrer`, página sem analytics |

## Decisão por plataforma

**Pendente** (F5-T03 passos 4 e 5). Preencher quando o usuário registrar os apps nos consoles e
informar o que cada console aceitou:

| Plataforma | Relay aceito? | Plano B se não | Verificado em |
|---|---|---|---|
| TikTok | Incerto | a definir | pendente |
| Meta (Instagram e Facebook) | Incerto | a definir (tipo de login e app review) | pendente |
| X | Incerto (decisão do F5-T08) | X fica desativado | pendente |

## Implementação atual

- Callback genérico (passo 3): `GET /api/v1/oauth/{plataforma}/callback` em `backend/src/autochannel/api/oauth/generic.py`. Porta do `state` conferida, uso único, PKCE. Implementado para TikTok; as demais plataformas respondem 409 até a decisão.
- Isenção do token: `api/oauth/paths.py`, usada pelo guard e pela camada de segurança.

## Consequências

Se uma plataforma não aceitar o relay, o plano B (dispositivo, código colado manualmente, ou
adiamento) muda o escopo de F5-T04, T05, T07 e T09. Isso volta ao usuário antes de seguir.
