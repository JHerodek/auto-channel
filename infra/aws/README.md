# Infraestrutura AWS (F6, opcional)

IaC em OpenTofu para o perfil `hybrid` do Auto-Channel: painel num EC2 `t3.micro` em modo `standard`,
SQLite no EBS com backup contínuo no S3 (Litestream), área de troca no S3 (`render/`), Lambda de render
fora de VPC e ECR para a imagem do Lambda. Arquitetura: `docs/ARQUITETURA.md` §2.4 e §8.3.

> **Aviso de custo.** Criar estes recursos **gera cobrança real** na sua conta AWS. Só o Lambda e o
> CloudFront são "sempre gratuitos". Antes de aplicar, leia `docs/guias/implantacao-aws.md`
> (o que cobra, quanto e como desligar tudo).

> **Regra do executor.** Este diretório é só código. O desenvolvedor do projeto valida com
> `tofu fmt -check` e `tofu validate`. **Nada aqui roda `tofu plan`, `tofu apply`, `tofu destroy`,
> `aws ...` ou `docker push`** sem você decidir e rodar com as **suas** credenciais.

## Pré-requisitos (ação do usuário)

1. Conta AWS **sua**, com cobrança configurada.
2. OpenTofu 1.8 ou superior instalado (`tofu version`).
3. Credenciais AWS **locais** no seu perfil (`aws configure sso` ou perfil com acesso programático).
   Nunca coloque chaves neste diretório nem em variáveis de arquivo versionado.
4. Um domínio seu, ou use `<IP>.sslip.io` (sem custo) depois que o IP existir.

## Arquivos

| Arquivo | Conteúdo |
|---|---|
| `versions.tf` | Versões do OpenTofu e do provedor `hashicorp/aws` (major 6), provedor e backend local |
| `variables.tf` | Região, nome do projeto, `admin_cidr`, `ac_domain`, versões e SHA-256 do Caddy e do Litestream |
| `s3.tf` | Bucket com bloqueio público, SSE-S3 (AES256), lifecycle de 3 regras e política sem TLS |
| `iam.tf` | Papel da EC2 com permissões em `render/*` e `backup/*`, leitura de `/auto-channel/*` no SSM e SSM Core |
| `ec2.tf` | VPC padrão, grupo de segurança (80/443 públicos; 22 só de `admin_cidr`), EC2 `t3.micro` `standard`, EBS gp3 30 GB cifrado, IMDSv2, EIP |
| `ecr.tf` | Repositório ECR da imagem do render (imutável, varredura no push, mantém 3 imagens) |
| `lambda_iam.tf` | Papel do Lambda (só logs e o segredo do callback) e grupo de logs com retenção de 7 dias |
| `lambda.tf` | Função Lambda de render (3 GB, 300 s, `reserved_concurrent_executions`), criada só com `lambda_image_uri` |
| `ssm.tf` | Segredo do callback HMAC (`SecureString`, criado só com valor informado) |
| `budget.tf` | Alarme de orçamento mensal com alertas em 50%, 80%, 100% real e 100% previsto |
| `outputs.tf` | `bucket_name`, `public_ip`, `instance_id`, `instance_role_arn`, `ecr_repository_url` |
| `files/bootstrap.sh` | Script de boot da EC2 (swap, binários com SHA-256, SSM, unidades, restore do banco) |
| `files/litestream.yml` / `files/litestream.service` | Configuração e unidade do backup contínuo |
| `../hybrid/Caddyfile`, `../hybrid/autochannel.service`, `../hybrid/autochannel.env.example` | Caddy, serviço do app e exemplo do arquivo de ambiente (sem segredos) |

Os testes de regras fixas estão em `backend/tests/unit/infra/test_iac_rules.py`. Eles falham se
alguém acrescentar RDS, NAT Gateway, KMS com chave do cliente, `vpc_config`, EIP sem `domain = "vpc"`,
modo de CPU `unlimited`, `0.0.0.0/0` fora das portas 80 e 443, ações ou recursos `"*"` fora de
`ssm:*`/`logs:CreateLogGroup`, chave de acesso IAM ou `force_destroy` ligado.

## Antes do primeiro `apply` (ação do usuário)

**1. Variáveis.** Use um arquivo `terraform.tfvars` **local** (ele já está no `.gitignore`) ou `-var`:

```hcl
# infra/aws/terraform.tfvars  (NÃO versionar)
ac_domain    = "painel.exemplo.com"   # ou "<IP>.sslip.io" depois do primeiro apply
admin_cidr   = "203.0.113.10/32"       # exemplo: seu IP. Vazio = só Session Manager
alert_email  = "voce@exemplo.com"
caddy_sha256     = "<hash do release oficial>"
litestream_sha256 = "<hash do release oficial>"
```

**2. Segredo do callback do Lambda.** Gere o valor **no seu terminal** e passe por variável de ambiente.
Nunca grave o valor em arquivo:

```bash
export TF_VAR_lambda_callback_secret="$(python -c 'import secrets; print(secrets.token_urlsafe(48))')"
```

**3. Parâmetros do SSM criados à mão** (o bootstrap lê estes nomes; o Terraform não os cria para não
guardar a KEK no estado). Use o console ou `aws ssm put-parameter` com `--type SecureString`:

- `/auto-channel/app-master-key`: a KEK do app (`APP_MASTER_KEY`), gerada conforme `.env.example`.
- `/auto-channel/setup-token`: token de uso único para o primeiro acesso ao painel (`AUTOCHANNEL_SETUP_TOKEN`).

Não cole esses valores no chat nem em arquivos do repositório.

**4. Hashes dos binários.** `caddy_sha256` e `litestream_sha256` vêm vazios. **Sem eles o bootstrap
recusa instalar os binários e a EC2 não sobe o painel.** Copie o SHA-256 do `tar.gz` linux amd64 da
página oficial de release de cada projeto (Caddy: `github.com/caddyserver/caddy/releases`; Litestream:
`github.com/benbjohnson/litestream/releases`) e confirme a versão em `variables.tf`. Anote a data da
verificação no commit. Também confirme o nome do asset do Litestream (`litestream-v<versão>-linux-amd64.tar.gz`).

## Ordem de uso

Todos os comandos abaixo são **ação do usuário**. Eles criam recursos reais e cobráveis.

```bash
cd infra/aws
tofu init
tofu plan -out=plano.tfplan      # revise: ~15 a 20 recursos, nenhum NAT, RDS ou KMS
tofu apply plano.tfplan          # cria recursos reais e COBRÁVEIS
```

Revise a saída do `plan` antes do `apply`. Se aparecer `aws_nat_gateway`, `aws_db_instance` ou
`aws_kms_key`, pare: é regressão do IaC.

### Fase 2: imagem e Lambda

Depois do primeiro `apply`, pegue a URL do ECR (`tofu output ecr_repository_url`). Então envie a imagem
do render (contrato em `docs/plano/F6-1-agente-storage-lambda.md`, F6-T03a):

```bash
ECR_URL="$(tofu output -raw ecr_repository_url)"
REGION="us-east-1"
aws ecr get-login-password --region "$REGION" | docker login --username AWS --password-stdin "${ECR_URL%%/*}"
docker build -f ../lambda-render/Dockerfile -t "$ECR_URL:v1" ../..
docker push "$ECR_URL:v1"
# Use o digest impresso no push (sha256:...) para pinar a imagem:
tofu apply -var "lambda_image_uri=$ECR_URL@sha256:<digest>"
```

Ajuste `lambda_max_concurrency` se a cota da conta recusar o teto de 5. Contas novas costumam ter cota baixa.
Depois do primeiro teste real (um segmento de 1 s), confira o consumo de GB-s no painel da AWS.

### Fase 3: domínio e primeiro acesso

1. Aponte o domínio (ou `<IP>.sslip.io`) para `public_ip` (saída do Terraform).
2. Pelo Session Manager (sem porta 22), confira o boot: `sudo cat /var/log/autochannel-bootstrap.log`.
3. Acesse o painel por HTTPS e faça o primeiro `setup` com o token de `/auto-channel/setup-token` e uma senha de
   no mínimo 12 caracteres. Depois disso o token deixa de funcionar.

## Restaurar o banco

O Litestream envia o SQLite para `s3://<bucket>/backup/autochannel.db`. O bootstrap já restaura no primeiro
boot (`-if-db-not-exists -if-replica-exists`). Para restaurar manualmente (ação do usuário, **na instância**,
via Session Manager):

```bash
sudo systemctl stop autochannel litestream
litestream restore -o /var/lib/autochannel/data/autochannel.db -integrity-check quick \
  s3://BUCKET/backup/autochannel.db
sudo systemctl start litestream autochannel
```

Troque `BUCKET` pelo valor de `tofu output -raw bucket_name`. O `-if-replica-exists` serve para o primeiro
boot, quando ainda não há backup.

**Teste de recuperação (trimestral).** Restaure para um arquivo de teste, nunca sobre o banco de produção,
e confira a integridade:

```bash
litestream restore -o /var/lib/autochannel/teste-restauracao.db s3://BUCKET/backup/autochannel.db
sqlite3 /var/lib/autochannel/teste-restauracao.db "PRAGMA integrity_check;"   # esperado: ok
rm /var/lib/autochannel/teste-restauracao.db
```

## Destruir

Não rode `tofu destroy` sem antes ler `docs/guias/implantacao-aws.md`, seção "Desligar a F6". O bucket
não é removido se tiver objetos (`force_destroy` está desligado de propósito), as imagens do ECR não são
apagadas (`force_delete = false`), e o Elastic IP, os volumes e os logs precisam de conferência manual.

## Pendências conhecidas

- **Entrega do app** à EC2 (`/opt/autochannel/venv`) não está definida no bootstrap. Hoje o serviço
  `autochannel` só sobe quando o binário já existir lá. `TODO(F6-T05)`.
- **Hashes do Caddy e do Litestream** pendentes (ver "Antes do primeiro apply", item 4).
- **Lock do provedor:** `.terraform.lock.hcl` cobre `linux_amd64`, `windows_amd64` e `darwin_arm64`.
