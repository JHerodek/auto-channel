# Render no Lambda (F6-T03a)

Imagem de contêiner que renderiza **um segmento** por invocação. Não acessa o banco, não usa
`boto3` e não leva credencial AWS: recebe o evento com URLs pré-assinadas e devolve o resultado.

## Arquivos

| Arquivo | Papel |
|---|---|
| `contract.py` | Modelo do evento (`dataclasses`, sem Pydantic). |
| `handler.py` | Baixa os insumos, valida, roda o FFmpeg, confere quadros e envia a saída. |
| `validate.py` | Re-export fino de `argcheck`. |
| `Dockerfile` | Imagem com o FFmpeg 8.1.3 de `ffmpeg.lock` (`linux-x64`) e as fontes de `render/fonts/`. |
| `../../backend/src/autochannel/render/ffmpeg/argcheck.py` | Fonte única do validador; a imagem copia só este arquivo. |

## Regras de segurança

- Os argumentos do FFmpeg passam por `validate_ffmpeg_args` **antes** de qualquer download.
- Só `http` e `https` são aceitos nas URLs (`file:`, `ftp:` e `data:` são recusados).
- Execução com lista de argumentos (`subprocess`, sem `shell=True`), com timeout.
- Limites: insumo de até 200 MB por arquivo, saída de até 200 MB (`MAX_OUTPUT_MB`).
- O diretório de trabalho em `/tmp` é apagado no `finally`, também em erro.

## Construir

Na raiz do repositório (o contexto precisa dos arquivos `ffmpeg.lock`, `scripts/` e `backend/`):

```bash
docker build -f infra/lambda-render/Dockerfile -t autochannel-lambda-render .
docker run --rm --entrypoint /opt/ffmpeg/ffmpeg autochannel-lambda-render -version
```

A imagem base é `public.ecr.aws/lambda/python:3.12`. Ela precisa ser baixável pela rede.

## Teste local com o emulador

```bash
bash scripts/lambda-local-test.sh
```

O script constrói a imagem se ela não existir, gera um clipe de 3 s com `ffmpeg -f lavfi`, serve
o clipe com `http.server` e recebe a saída com um receptor `PUT`, ambos no IP da rede bridge do
Docker. Depois sobe o contêiner com o emulador do Lambda (porta 9000) e envia o evento. Saída
esperada: `status: ok` e `frame_count: 90`. Nenhuma variável AWS é passada ao contêiner.

## Estado da verificação

Verificado em 26/11/2026 (sessão de build com acesso a `public.ecr.aws` e ao CDN de blobs):

- `docker build` concluiu; FFmpeg e ffprobe 8.1.3 (`ffmpeg.lock`) dentro da imagem; ~315 MB comprimidos.
- `bash scripts/lambda-local-test.sh` → `status: ok`, `frame_count: 90`.
- `uv run pytest tests/unit/lambda_render` → 46 passaram (inclui o render com o FFmpeg real).

Sem acesso ao CDN de blobs do ECR Public, o build falha na camada base; o passo de `dnf` foi removido
do estágio de fetch porque o `fetch-ffmpeg` extrai `.tar.xz` com `tarfile`.

## Callback assinado (F6-T03b)

O handler termina com um POST para `callback.url`, assinado com `signing.py` (HMAC sobre o
corpo cru, janela de 300 s). O segredo vem de `LAMBDA_CALLBACK_SECRET` (preenchido pelo OpenTofu
a partir do SSM). Erro de render gera callback `status=error` e **relança**: por isso a função
precisa de `maximum_retry_attempts = 0` (F6-T04b), senão o Lambda repete e cobra de novo.

`Dockerfile.dockerignore` (ao lado do Dockerfile) restringe o contexto a esses arquivos.

## Não faz parte desta tarefa

- Disparo pelo backend e rota de callback: F6-T03b (implementados; ver abaixo).
- Envio da imagem ao ECR e criação da função: F6-T04b, ação do usuário na conta AWS.
