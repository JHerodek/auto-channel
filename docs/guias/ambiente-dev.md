# Ambiente de desenvolvimento (Docker Compose)

Sobe a API (com o FFmpeg fixado em `ffmpeg.lock`) e o frontend com recarga automática. Para o app desktop, veja `docs/guias/instalacao-desktop.md` (F2).

## Requisitos

- Docker com Compose v2
- Para rodar fora do Docker: [uv](https://docs.astral.sh/uv/) (backend), Node 22 e pnpm (frontend)

## Primeiro acesso

```bash
cp .env.example .env          # opcional: o Compose funciona sem .env
docker compose --profile local up -d --build
docker compose ps
```

| Serviço | Endereço | Observação |
|---|---|---|
| API (`app`) | http://127.0.0.1:8000 | `GET /healthz` responde `{"status":"ok",...}` |
| Frontend | http://127.0.0.1:5173 | Vite com HMR; `/api` é repassado para a API |

As portas ficam só em `127.0.0.1` (ADR-012). O banco e os arquivos ficam em `./data` (fora do git).

## Dia a dia

```bash
docker compose logs -f app                 # logs da API
docker compose --profile local down        # parar (mantém ./data)
docker compose --profile local up -d --build   # reconstruir após mudar dependências
```

Mudanças em `frontend/` recarregam sozinhas. Para o backend, reconstrua a imagem (`--build`) ou rode fora do Docker (`cd backend && uv run uvicorn autochannel.api.main:app --reload`).

## Problemas comuns

- **Porta ocupada:** troque o lado esquerdo da porta em `docker-compose.yml` (ex.: `127.0.0.1:5174:5173`).
- **Build lento na primeira vez:** o FFmpeg (~150 MB) é baixado e conferido pelo SHA-256; as execuções seguintes usam o cache de camadas.
