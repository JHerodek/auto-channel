# Lambda de render (F6-T03a)

Imagem de contêiner com o FFmpeg fixado em `ffmpeg.lock` e um `handler` que renderiza **um segmento**.

- **Sem banco e sem credencial AWS.** Entrada e saída são URLs pré-assinadas do evento.
- Contrato do evento: `contract.py`. Validação de argumentos: `argcheck.py` (cópia única do backend).
- Testes unitários: `backend/tests/unit/lambda_render` (sem Docker, com fakes).

## Construir (local, sem AWS)

```powershell
docker build -f infra/lambda-render/Dockerfile -t autochannel-lambda-render .
docker run --rm --entrypoint /opt/ffmpeg/ffmpeg autochannel-lambda-render -version
```

## Enviar ao ECR e criar a função (Ação do usuário)

O envio ao ECR (`docker push`) e o `tofu apply` com `lambda_image_uri` usam a conta AWS
**do usuário** e criam recursos cobráveis. Veja `infra/aws/README.md` e `docs/guias/implantacao-aws.md`.
