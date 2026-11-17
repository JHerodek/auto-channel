---
name: deploy
description: Use quando o usuário pedir para subir, atualizar ou testar o Auto-Channel localmente (Docker Compose de desenvolvimento) ou para gerar/testar o instalador desktop Electron (build, empacotamento, release). Não cobre nuvem/AWS, que é a fase opcional F6.
---

# Deploy local

Há dois alvos. Pergunte qual, se não estiver claro:

## A) Ambiente de desenvolvimento (Docker Compose)
1. Confira os pré-requisitos: Docker rodando e `.env` presente (copiado de `.env.example`; **não leia nem exiba** valores de segredos).
2. `docker compose --profile local up -d --build`
3. As migrações rodam na subida do `app`. Para rodar à mão: `docker compose exec app uv run alembic upgrade head`.
4. Verifique a saúde: `docker compose ps` e `GET http://127.0.0.1:8080/healthz` e `/readyz` (o token por instância aparece em `docker compose logs app`).
5. Em caso de falha: `docker compose logs --tail=200 <serviço>`. Diagnostique antes de reiniciar.
6. **Nunca** apague `./data/` nem use `docker compose down -v` sem confirmação explícita, porque isso apaga o banco SQLite e o storage locais.

## B) Instalador desktop (Electron)
Siga o checklist em [deploy-config.md](deploy-config.md):
1. Build do frontend → sidecar do backend → FFmpeg → `desktop` (`pnpm dist`).
2. Teste de fumaça do instalador (de preferência em VM Windows limpa).
3. Release (tag `vX.Y.Z` + GitHub Release) **somente se o usuário pedir explicitamente**. Publicar release é ação externa.

Ao final, informe o que foi executado, a saída relevante e o que não foi verificado.
