# Instalação do desktop (guia de desenvolvimento)

Este guia cobre como gerar e checar as peças do app desktop. A instalação para usuários finais (instalador, reparo e desinstalação) chega nas fases F2-T09 a F2-T17.

## Gerar o backend empacotado

O backend vira um executável com PyInstaller (modo `onedir`). Na raiz do repositório:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/build-backend.ps1
```

O script sincroniza as dependências, roda o PyInstaller e o teste de fumaça (`backend/packaging/smoke.py`). O resultado fica em `backend/dist/autochannel-server/autochannel-server.exe`.

O executável aceita:

- `serve --port <porta>`: sobe a API local em `127.0.0.1`.
- `--repair`: confirma o reparo. Por enquanto não faz nada além disso; o reparo completo chega na F2-T11.

A pasta de dados vem da variável `AUTOCHANNEL_DATA_DIR`. Sem ela, o banco fica em `./data/autochannel.db`.

O token da instância vem de `AUTOCHANNEL_INSTANCE_TOKEN`. Fora do perfil `dev`, precisa ter ao menos 32 caracteres.
