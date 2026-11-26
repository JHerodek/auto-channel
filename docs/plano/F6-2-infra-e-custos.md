# F6, Nuvem opcional (parte 2): infraestrutura OpenTofu, perfil híbrido e custos

> Leia primeiro [README.md](README.md) e a [parte 1 da F6](F6-1-agente-storage-lambda.md) (regras de segurança da F6, nomes a conferir). Tarefas: F6-T04a, F6-T04b, F6-T05, F6-T06.
>
> **Regras desta parte (não negociáveis):**
> 1. O executor **só** roda `tofu fmt`, `tofu init -backend=false` e `tofu validate` (não tocam nenhuma conta). **`tofu plan`, `tofu apply`, `tofu destroy`, `aws ...` e `docker push` para o ECR são "Ação do usuário"**, com as credenciais dele, e o executor **nunca** os executa, nem "só para ver". O hook do projeto já pede confirmação para `tofu apply/destroy` e `aws`; isso **não** é autorização para insistir.
> 2. **Regras fixas do IaC** (ARQUITETURA §2.4): **sem RDS, sem NAT Gateway, sem KMS com chave do cliente (CMK), Lambda sem `vpc_config`**, nenhuma função com acesso ao banco, EC2 em modo `standard`. O T04a cria um **teste automático** que falha se algum `.tf` violar isso.
> 3. Nunca versionar `*.tfstate`, `.terraform/`, `*.tfvars` nem qualquer chave. Valores sensíveis entram por variável marcada `sensitive = true` ou por SSM; **nunca** no código.
> 4. Peça revisão aos agentes `security-auditor` e ao especialista em DevOps (use `devops-config-reviewer` do plugin `cartographer`, ou `general-purpose` com a lista de regras acima, se ele não estiver disponível) ao fim de T04a, T04b e T05.
>
> **Verificado em 17/11/2026** (Context7): OpenTofu declara provedores em `terraform { required_providers { aws = { source = "hashicorp/aws", version = ">= ..." } } }`; `tofu providers lock -platform=...` grava os *hashes* do `.terraform.lock.hcl`; Litestream 0.5.x usa `litestream.yml` com `dbs: - path: ... replica: url: s3://BUCKET/PATH` e restaura com `litestream restore -o <arquivo> s3://BUCKET/PATH` (opção `-if-replica-exists` devolve sucesso quando não há backup e `-integrity-check quick` valida depois). **Verificado em 24/11/2026** (Context7): a major atual do provedor `hashicorp/aws` é a **6.x** (ex.: 6.33); antes de escrever, leia o guia de upgrade da v6 (`website/docs/guides/version-6-upgrade`). **Confira na documentação oficial do provedor AWS** os nomes de argumento de cada recurso antes de escrever (`aws_instance`, `aws_s3_bucket_lifecycle_configuration`, `aws_lambda_function`, `aws_ecr_repository`, `aws_iam_*`, `aws_budgets_budget`); eles mudam entre versões maiores.

---

### F6-T04a · OpenTofu: EC2 micro (`standard`) + EBS + S3 + IAM mínimo
**Branch:** `feat/f6-t04a-tofu-core` · **Tempo:** ~7 h (7 passos) · **Depende de:** F6-T02
**Leia antes:** `docs/ARQUITETURA.md` §2.4 (tabela inteira) e §8.3, ficha [F6-T02](F6-1-agente-storage-lambda.md) (regras de lifecycle).
**Resultado observável:** `tofu validate` passa em `infra/aws/` e o teste de regras fixas falha se alguém acrescentar RDS, NAT, KMS CMK ou `vpc_config`.

**Passo 1 — Teste das regras fixas (arquivos: `backend/tests/unit/infra/test_iac_rules.py`, `.gitignore`; ~45 min)**
O teste lê todos os `infra/aws/**/*.tf` como texto (remova comentários `#`/`//`) e **falha** se encontrar: `aws_db_instance`, `aws_rds_`, `aws_nat_gateway`, `aws_kms_key`, `vpc_config`, `aws_eip` sem `domain`, `cpu_credits = "unlimited"`, ou `0.0.0.0/0` em porta diferente de 80 e 443. Casos de auto-teste com trechos em *string* (um limpo e um por violação). Acrescente ao `.gitignore`: `infra/aws/.terraform/`, `*.tfstate`, `*.tfstate.*`, `*.tfvars`, `crash.log`. **O arquivo `.terraform.lock.hcl` é versionado.**
**Verifique:** `uv run pytest tests/unit/infra -q` → verde (sem `.tf` ainda, o teste passa por vazio; os casos em *string* provam as regras).

**Passo 2 — Versões e variáveis (arquivos: `infra/aws/versions.tf`, `variables.tf`; ~40 min)**
```hcl
terraform {
  required_version = ">= 1.8"
  required_providers {
    aws = { source = "hashicorp/aws", version = "~> 6.0" }   # major 6 conferida em 24/11/2026
  }
}

provider "aws" {
  region = var.region
}

variable "region" {
  type    = string
  default = "us-east-1"
}

variable "project_name" {
  type    = string
  default = "auto-channel"
}

variable "admin_cidr" {
  type        = string
  description = "Seu IP em CIDR para SSH (ou vazio para só SSM)"
  default     = ""
}

variable "lambda_max_concurrency" { # usado no T04b
  type    = number
  default = 5
}
```
(Em HCL, um bloco numa linha só aceita **um** argumento; por isso as variáveis ficam em várias linhas. O `tofu fmt` alinha os `=`.)
Estado: **backend local** (sem S3/DynamoDB de estado: custo zero e simples); documente no cabeçalho que o `terraform.tfstate` fica fora do git e deve ser **copiado para um lugar seguro** pelo usuário.
**Verifique:** `cd infra/aws && tofu fmt -check && tofu init -backend=false && tofu validate` → `Success! The configuration is valid.` (o `init` baixa o provedor do registro, **não** acessa a conta). Se o `init` precisar de rede e estiver bloqueada → pare e pergunte.

**Passo 3 — Bucket S3 com lifecycle (arquivo: `infra/aws/s3.tf`; ~70 min)**
Recursos: `aws_s3_bucket` (nome `${var.project_name}-${data.aws_caller_identity.current.account_id}`), `aws_s3_bucket_public_access_block` (**os 4 bloqueios `true`**), `aws_s3_bucket_server_side_encryption_configuration` com `sse_algorithm = "AES256"` (**SSE-S3**, nunca `aws:kms` com CMK), `aws_s3_bucket_ownership_controls` (`BucketOwnerEnforced`), `aws_s3_bucket_lifecycle_configuration` com as **3 regras de `lifecycle_rules()` da F6-T02** (prefixo `render/` → 1 dia; tag `retention=ephemeral` → 1 dia; abortar *multipart* em 1 dia). O prefixo `backup/` (Litestream, T04b) **não** entra em nenhuma regra de expiração. O bucket **não** guarda arquivos finais (o storage principal é local; ver o topo da F6-1). Política do bucket: nega tráfego sem TLS (`aws:SecureTransport = false`).
Teste (acrescente ao `test_iac_rules.py`): lê `s3.tf` e confirma 3 regras com `days = 1`, nenhuma regra com filtro `backup/` e a ausência de `kms`; compara os números com `lifecycle_rules()`.
**Verifique:** `tofu fmt -check && tofu validate` → válido; `uv run pytest tests/unit/infra -q` → verde.

**Passo 4 — IAM mínimo da instância (arquivo: `infra/aws/iam.tf`; ~80 min)**
Papel `ec2` (assume `ec2.amazonaws.com`) com **três** políticas anexadas, cada uma com `Resource` explícito (nunca `"*"` em ação de dados):
1. S3: `s3:GetObject`, `s3:PutObject`, `s3:DeleteObject`, `s3:PutObjectTagging` em `arn:...:bucket/render/*` e `bucket/backup/*` (não há `projects/*` no S3); `s3:ListBucket` no bucket com `Condition` de prefixo;
2. SSM Parameter Store: `ssm:GetParameter` em `arn:...:parameter/auto-channel/*` (a KEK e os segredos de infra; parâmetros *standard* gratuitos; `SecureString` com a chave **gerenciada pela AWS**, nunca CMK);
3. `AmazonSSMManagedInstanceCore` (acesso por Session Manager **sem abrir a porta 22**).
Perfil de instância (`aws_iam_instance_profile`). **Não** crie chaves de acesso de usuário IAM.
Teste: nenhum `Action = "*"` nem `Resource = "*"` fora de `ssm:...`/`logs:CreateLogGroup` (liste as exceções no teste).
**Verifique:** `tofu validate` e `uv run pytest tests/unit/infra -q` → verdes.

**Passo 5 — Rede, EC2 e EBS (arquivo: `infra/aws/ec2.tf`; ~90 min)**
Use a **VPC padrão** e uma sub-rede pública (`data "aws_vpc" "default"`, `data "aws_subnets"`): **sem criar VPC, sem NAT, sem sub-rede privada**. Grupo de segurança: entrada **80 e 443** de `0.0.0.0/0` (Caddy/ACME), **22 só** de `var.admin_cidr` (e **nenhuma** regra se vazio); saída liberada. Instância: `instance_type = "t3.micro"`, `credit_specification { cpu_credits = "standard" }`, AMI Amazon Linux 2023 por `data "aws_ami"` (filtro `al2023-ami-*-x86_64`, `most_recent`), `metadata_options { http_tokens = "required" }` (IMDSv2), disco raiz `gp3` de **30 GB** com `encrypted = true` (chave gerenciada pela AWS, **sem** `kms_key_id`), `iam_instance_profile`, `user_data` mínimo (swap de 2 GB e `dnf update`; o resto vem no T05). `aws_eip` (`domain = "vpc"`) associada à instância.
**Verifique:** `tofu fmt -check && tofu validate` → válido; `uv run pytest tests/unit/infra -q` → verde (nenhum NAT, nenhum KMS).

**Passo 6 — Saídas e documentação (arquivos: `infra/aws/outputs.tf`, `infra/aws/README.md`; ~40 min)**
Saídas: `bucket_name`, `public_ip`, `instance_id`, `instance_role_arn`. O `README.md` (pt-BR) explica: pré-requisitos (conta AWS própria, `tofu` instalado, perfil de credenciais **local do usuário**), a **ordem de uso** (os comandos abaixo são do usuário) e o aviso de custo (link para `docs/guias/implantacao-aws.md`, criado no T06):
```bash
cd infra/aws
tofu init
tofu plan -out=plano.tfplan      # Ação do usuário: revisar o que será criado
tofu apply plano.tfplan          # Ação do usuário: cria recursos reais e COBRÁVEIS
```
**Verifique:** `tofu fmt -check` → sem diferenças; o `README.md` não contém chaves nem IDs de conta reais (`grep -rniE "AKIA|[0-9]{12}" infra/aws --include=*.md --include=*.tf` → nada).

**Passo 7 — Ação do usuário: `tofu plan` (~15 min) — adiado para a Etapa final (nuvem)**
Este passo usa a conta AWS real e **não bloqueia** o fechamento da tarefa (o código/IaC fecha com `tofu validate` e o teste de regras fixas). Ele roda na Etapa final, só se o usuário decidir usar a F6. Nesse momento o executor **para** e pede ao usuário: "rode `tofu plan` com suas credenciais e me diga **quantos recursos** serão criados e se aparece algum recurso fora da lista (S3 + políticas, IAM, SG, EC2, EIP)". Esperado: ~15–20 recursos, **nenhum** `aws_nat_gateway`, `aws_db_instance` ou `aws_kms_key`. **Não** cole nada sensível no chat.

**Fechamento:** gate do backend (`uv run pytest tests/unit/infra`) · `tofu fmt -check` e `tofu validate` · `# TODO(F6-T04b)` para Lambda/ECR/Litestream · revisão do `security-auditor` e do especialista em DevOps · marcar `- [x] **F6-T04a**` · commit: `feat(infra): OpenTofu com EC2 standard, EBS, S3 com lifecycle e IAM mínimo`.

---

### F6-T04b · OpenTofu: Lambda sem `vpc_config`, ECR e Litestream
**Branch:** `feat/f6-t04b-tofu-lambda` · **Tempo:** ~6 h (6 passos) · **Depende de:** F6-T04a, F6-T03a
**Leia antes:** `docs/ARQUITETURA.md` §2.4 (Lambda, ECR, regra de RAM), ficha [F6-T03a](F6-1-agente-storage-lambda.md) (contrato da imagem), documentação oficial do Litestream (S3).

**Passo 1 — ECR (arquivo: `infra/aws/ecr.tf`; ~40 min)**
`aws_ecr_repository` (`image_scanning_configuration { scan_on_push = true }`, `image_tag_mutability = "IMMUTABLE"`, `force_delete = false`) e `aws_ecr_lifecycle_policy` mantendo **só as 3 últimas imagens** (o Free Tier do ECR é 500 MB; a imagem tem < 500 MB). Saída `ecr_repository_url`.
**Verifique:** `tofu fmt -check && tofu validate` → válido.

**Passo 2 — Papel e política do Lambda (arquivo: `infra/aws/lambda_iam.tf`; ~50 min)**
Papel `lambda` (assume `lambda.amazonaws.com`) com: logs (`AWSLambdaBasicExecutionRole`) e **uma** política que permite **apenas** `ssm:GetParameter` em `.../parameter/auto-channel/lambda-callback-secret`. **Sem** acesso ao S3 (a função usa URLs pré-assinadas), **sem** acesso a banco, **sem** `ec2:*` (isso também elimina a necessidade de VPC). Grupo de logs `aws_cloudwatch_log_group` com **retenção de 7 dias** (logs sem retenção custam para sempre).
**Verifique:** `uv run pytest tests/unit/infra -q` → verde (o teste do T04a já recusa `Action = "*"`).

**Passo 3 — Função Lambda em duas fases (arquivo: `infra/aws/lambda.tf`; ~80 min)**
A função precisa de uma imagem já enviada ao ECR. Por isso: `variable "lambda_image_uri" { type = string default = "" }` e `count = var.lambda_image_uri == "" ? 0 : 1` em `aws_lambda_function`:
```hcl
resource "aws_lambda_function" "render" {
  count         = var.lambda_image_uri == "" ? 0 : 1
  function_name = "${var.project_name}-render"
  package_type  = "Image"
  image_uri     = var.lambda_image_uri
  role          = aws_iam_role.lambda.arn
  architectures = ["x86_64"]
  memory_size   = 3072        # 3 GB (ARQUITETURA §4.4 item 9)
  timeout       = 300
  reserved_concurrent_executions = var.lambda_max_concurrency   # teto de 5
  ephemeral_storage { size = 2048 }
  environment { variables = { MAX_OUTPUT_MB = "200" } }
  # SEM vpc_config: a função fica fora de VPC (sem NAT, regra fixa)
}
```
Observe: o `reserved_concurrent_executions` precisa caber na cota da conta (contas novas têm limite baixo; se o plano reclamar, o usuário reduz a variável: **documente isso** no `infra/aws/README.md`). **Sem** URL de função pública (`aws_lambda_function_url`): a invocação é só por `lambda:InvokeFunction` do papel da instância (acrescente essa permissão ao papel `ec2` do T04a, restrita ao ARN da função) e o retorno é o callback HTTPS assinado.
**Verifique:** `tofu fmt -check && tofu validate` → válido; `uv run pytest tests/unit/infra -q` → verde (nenhum `vpc_config`).

**Passo 4 — Segredo do callback e Litestream (arquivos: `infra/aws/ssm.tf`, `infra/aws/files/litestream.yml`; ~50 min)**
`aws_ssm_parameter` `SecureString` em `/auto-channel/lambda-callback-secret` com `lifecycle { ignore_changes = [value] }` e valor inicial vindo de `var.lambda_callback_secret` (`sensitive = true`); **o usuário gera o valor** (`python -c "import secrets; print(secrets.token_urlsafe(48))"`) e o passa por variável de ambiente `TF_VAR_lambda_callback_secret`, nunca em arquivo. Litestream (`files/litestream.yml`, formato verificado em 17/11/2026):
```yaml
dbs:
  - path: /var/lib/autochannel/data/autochannel.db
    replica:
      url: s3://${BUCKET}/backup/autochannel.db
```
(O `${BUCKET}` é expandido pelo Litestream a partir de variável de ambiente; sem credencial no arquivo: o acesso vem do **papel da instância**.) Unidade `files/litestream.service` (`ExecStart=/usr/bin/litestream replicate -config /etc/litestream.yml`, `Restart=always`, `EnvironmentFile=/etc/autochannel.env`).
**Verifique:** `tofu fmt -check && tofu validate` → válido; `python -c "import yaml; yaml.safe_load(open('infra/aws/files/litestream.yml'))"` (ou `uvx --from pyyaml python -c ...`) → sem saída.

**Passo 5 — Roteiro de restauração (arquivo: `infra/aws/README.md`; ~40 min)**
Acrescente "Restaurar o banco" (comandos para o **usuário** rodar na instância; **não** execute):
```bash
sudo systemctl stop autochannel litestream
litestream restore -o /var/lib/autochannel/data/autochannel.db -integrity-check quick \
  s3://BUCKET/backup/autochannel.db
sudo systemctl start litestream autochannel
```
(`-if-replica-exists` serve para o primeiro *boot*, quando ainda não há backup.) E o **teste de recuperação** trimestral: restaurar para um arquivo **de teste** (`-o /tmp/teste.db`) e conferir `PRAGMA integrity_check` → `ok`.
**Verifique:** o trecho aparece no README; `grep -n "restore" infra/aws/README.md` → ≥ 2 linhas.

**Passo 6 — Ações do usuário, em ordem (~20 min) — adiadas para a Etapa final (nuvem)**
Estas ações usam a AWS real e **não bloqueiam** o fechamento da tarefa (só o código/IaC). Rodam na Etapa final, só se o usuário decidir usar a F6. Nesse momento o executor **para** e entrega a lista ao usuário, com o aviso "cria recursos reais e cobráveis":
1. `tofu apply` do T04a (já feito) → pega a saída `ecr_repository_url`.
2. `aws ecr get-login-password ... | docker login ...` e `docker push` da imagem do T03a (comandos exatos no README, com a conta do usuário).
3. `tofu apply -var lambda_image_uri=<url>@sha256:...` (Lambda criado).
4. **Primeiro teste real do Lambda** com um segmento de 1 s e conferir o consumo de GB-s no painel.
**Fechamento:** `tofu fmt -check`, `tofu validate`, `uv run pytest tests/unit/infra -q` · revisão do `security-auditor` e do especialista em DevOps · marcar `- [x] **F6-T04b**` (só o código/IaC; o `apply` real é do usuário) · commit: `feat(infra): Lambda de render fora de VPC, ECR e backup contínuo do SQLite com Litestream`.

---

### F6-T05 · Perfil `hybrid`: Caddy, HTTPS, login obrigatório e desktop como agente
**Branch:** `feat/f6-t05-hybrid-profile` · **Tempo:** ~8,5 h (7 passos) · **Depende de:** F6-T04a, F6-T01b
**Leia antes:** ADR-012 e `docs/ARQUITETURA.md` §6 (login: "no painel online da F6, o login é **obrigatório** e não pode ser desligado") e §8.3, fichas [F0-T25 e F0-T26](F0-3-login-manual-externa.md), ficha [F6-T01a](F6-1-agente-storage-lambda.md). Documentação oficial do Caddy v2 (`reverse_proxy`, `flush_interval`, HTTPS automático).
**Resultado observável:** em `deploy_profile=hybrid` o login é obrigatório, o cookie é `Secure`, as rotas de agente existem e o Caddyfile publica tudo por HTTPS; o desktop pode rodar como agente.

**Passo 1 — Segurança do perfil `hybrid` (arquivos: `api/security.py`, `config.py`; ~90 min)**
No `build_security_settings` (F0-T09): em `hybrid`, o **token de instância deixa de ser exigido** (o navegador do usuário não tem como recebê-lo; a barreira é o **login**), `allowed_hosts` e `allowed_origins` vêm de `AUTOCHANNEL_PUBLIC_HOST` (ex.: `painel.exemplo.com`; **HTTPS**), e o **cookie de sessão** ganha `Secure` (hoje o `set_cookie` em `api/v1/auth.py`, perto da linha 71, só tem `samesite="strict"`: acrescente `secure=settings.deploy_profile == "hybrid"`). O bind continua `127.0.0.1` (quem fala com a internet é o Caddy). Regras em `hybrid`: `login_enabled` é **forçado** a verdadeiro; `POST /api/v1/auth/disable` → `403 auth.login_required_in_hybrid`; `POST /api/v1/auth/recover` **não** desliga o login (só troca a senha com o código).
**Primeiro acesso:** a rota `POST /api/v1/auth/setup` **não existe** hoje (as rotas reais são `status`, `login`, `logout`, `enable`, `disable`, `change-password`, `recovery-code`, `recover`); crie-a reaproveitando `service.enable_login` e acrescente-a às duas listas de isenção (`TOKEN_EXEMPT_PATHS` e `EXEMPT_PATHS`). Em `hybrid`, `POST /api/v1/auth/enable` responde 409 (o login já é obrigatório). Sem senha definida, só `setup` funciona e exige o **token de configuração** (`AUTOCHANNEL_SETUP_TOKEN`, vindo do SSM; uso único) + a senha nova (mín. 12 caracteres em `hybrid`). Depois disso, o `setup` responde 409.
Testes (matriz `deploy_profile` × rota): `hybrid` sem sessão → 401 em `GET /api/v1/projects`; `disable` → 403; `setup` com token errado → 401; `setup` certo → 204 e o 2º `setup` → 409; Host fora da lista → 400; em `dev` nada mudou (suíte antiga verde).
**Verifique:** `uv run pytest tests/integration/api -q -k hybrid` → verde, e `uv run pytest -q` → toda a suíte verde.

**Passo 2 — `reset-login` recusado em `hybrid` (arquivo: `autochannel/cli.py`; ~30 min)**
`autochannel reset-login` em `hybrid` → sai com código 2 e a mensagem "No painel online o login é obrigatório; use o código de recuperação para trocar a senha". Teste: `main(["reset-login"])` com `DEPLOY_PROFILE=hybrid` → `SystemExit(2)` e `login_enabled` continua verdadeiro.
**Verifique:** teste passa.

**Passo 3 — Caddy e serviços (arquivos: `infra/hybrid/Caddyfile`, `infra/hybrid/autochannel.service`, `infra/hybrid/autochannel.env.example`; ~80 min)**
`Caddyfile` (confira a sintaxe atual na documentação do Caddy):
```
{$AC_DOMAIN} {
  encode zstd gzip
  header {
    Strict-Transport-Security "max-age=31536000"
    X-Content-Type-Options "nosniff"
    -Server
  }
  handle /api/* {
    reverse_proxy 127.0.0.1:8000 {
      flush_interval -1        # SSE sem buffer (/api/v1/events)
    }
  }
  handle {
    root * /srv/autochannel/frontend
    try_files {path} /index.html
    file_server
  }
}
```
`AC_DOMAIN` pode ser um domínio do usuário **ou** `<IP>.sslip.io` (zero custo; o usuário decide). Unidade `autochannel.service` (usuário não privilegiado `autochannel`, `ExecStart` do `autochannel serve --port 8000`, `Restart=always`, `EnvironmentFile`, `ProtectSystem=strict`, `ReadWritePaths=/var/lib/autochannel`, `NoNewPrivileges=true`). `autochannel.env.example` lista `DEPLOY_PROFILE=hybrid`, `AUTOCHANNEL_PUBLIC_HOST`, `DATABASE_URL`, `STORAGE_BACKEND=local` (storage principal no EBS), `S3_BUCKET` (área de troca e backup), `RENDER_BACKENDS=agent,lambda,inline`, **sem valores secretos** (a KEK e o setup token vêm do SSM no *boot*).
**Verifique:** `caddy validate --config infra/hybrid/Caddyfile` (se o Caddy estiver instalado localmente; senão `docker run --rm -v "$PWD/infra/hybrid:/etc/caddy" caddy:2 caddy validate --config /etc/caddy/Caddyfile`) → `Valid configuration`.
Se falhar: `{$AC_DOMAIN}` vazio → defina `AC_DOMAIN=teste.local` só para validar.

**Passo 4 — Integrar ao `user_data` do EC2 (arquivos: `infra/aws/files/bootstrap.sh`, `infra/aws/ec2.tf`; ~80 min)**
Script de *boot* idempotente (`set -euo pipefail`): instala Caddy e Litestream, cria o usuário e as pastas, **busca a KEK e o setup token no SSM** (`aws ssm get-parameter --with-decryption`, usando o papel da instância) e grava `/etc/autochannel.env` com permissão `0600`, instala as unidades, faz `litestream restore -if-db-not-exists -if-replica-exists` **antes** de iniciar o app, e habilita `litestream`, `autochannel` e `caddy`. O `ec2.tf` passa a usar `templatefile("files/bootstrap.sh", {...})` (sem segredos no *template*). Nada de `curl | bash` de fonte desconhecida: baixe os binários de **releases oficiais com SHA-256 fixado** em variáveis do `.tf` (o executor confirma os hashes na página oficial de cada release e registra a data).
**Verifique:** `shellcheck infra/aws/files/bootstrap.sh` (se disponível) → sem erros; `tofu fmt -check && tofu validate` → válido; `uv run pytest tests/unit/infra -q` → verde.

**Passo 5 — Desktop em modo agente (arquivos: `autochannel/cli.py`, `agent/config.py`, `desktop/src/main/agent.ts`; ~90 min)**
CLI: `autochannel agent run --url https://painel.exemplo.com --token-file <arquivo> --signing-key-file <arquivo>` (lê os segredos de **arquivos**, nunca de argumentos de linha de comando, que aparecem na lista de processos) e chama `AgentRunner.run_once()` em laço, com *backoff* em erro de rede. No desktop (F2-T04/F2-T06): `desktop/src/main/agent.ts` (novo) sobe o subprocesso pelo mesmo caminho do backend (`desktop/src/main/sidecar/exec.ts` e `supervisor.ts`) quando "Modo agente" está ligado em Configurações › Sistema (`frontend/src/features/settings/system/`), guarda o token e a chave no `safeStorage` pelo `desktop/src/main/vault.ts` (F2-T05) e mostra o estado na bandeja (`tray.ts`/`tray-menu.ts`). O agente usa `libx264` (contrato da F6-1), mesmo com GPU. **Só conexões de saída HTTPS**; nenhuma porta aberta no PC.
Testes: Python — `agent run` sem `--token-file` → erro de uso; com arquivo ausente → erro claro; laço com `AgentClient` falso e `stop` após 2 voltas. TypeScript (Vitest) — o *wrapper* monta os argumentos com **caminhos de arquivo** e não com o segredo em texto.
**Verifique:** `uv run pytest tests/unit/agent -q` → verde; `cd desktop && pnpm lint && pnpm typecheck && pnpm test` → verdes.

**Passo 6 — Migrar do desktop e carga do EC2 (arquivos: `docs/guias/implantacao-aws.md` (seção inicial; o T06 completa), `backend/tests/unit/test_hybrid_defaults.py`; ~80 min)**
O painel `hybrid` é **outra instalação**, com outro SQLite. Os projetos do desktop chegam por backup e restauração (F2-T08), que já existem na CLI:
1. **Ação do usuário (Etapa final):** no desktop, Configurações › Backup (ou `autochannel backup`) → arquivo `.zip`.
2. Copiar o `.zip` para o EC2 pelo Session Manager (sem abrir a porta 22) e rodar `autochannel restore <arquivo>` com o serviço parado.
3. **A KEK não vai no backup** (`backup/manifest.py`: `kek_included` é sempre falso): as credenciais (Gemini, OAuth das redes) chegam ilegíveis. O app já sinaliza isso (`credentials_need_reconnect` em `GET /api/v1/system/status`, F2-T14); o guia manda reconectar cada credencial no painel.
Documente esses 3 itens no guia, com os comandos marcados como **Ação do usuário**.
**Carga do EC2 (t3.micro, 1 GiB + 2 GB de swap, CPU `standard`):** só o `render.segment` sai da máquina. Alinhamento (faster-whisper), áudio mestre, `render.assemble`, thumbnails e reenquadramento do Short continuam no EC2. Publicar e agendar com o PC desligado funciona (é o marco da fase); produzir um vídeo inteiro com o PC desligado é **lento**. Escreva isso no guia, sem prometer tempo. Teste: com `DEPLOY_PROFILE=hybrid` e sem `RENDER_BACKENDS` no ambiente, o padrão efetivo é `["agent", "lambda", "inline"]`; em `desktop`, continua `["inline"]`.
**Verifique:** `uv run pytest tests/unit/test_hybrid_defaults.py -q` → verde; `grep -n "kek_included\|reconectar" docs/guias/implantacao-aws.md` → ≥ 2 linhas.

**Passo 7 — Guia do agente e fechamento (arquivo: `docs/guias/render-agent.md`; ~40 min)**
Crie o guia (pt-BR): criar o agente na tela (T01b), onde ficam o token e a chave, como ligar o modo agente no desktop ou rodar `autochannel agent run` como serviço (Windows: tarefa agendada ou serviço; Linux: unidade `systemd`), GPU, e como **revogar**. Atualize a legenda do `docs/README.md` (`render-agent.md` de 📝 para ✅).
**Ação do usuário (Etapa final, depois do `apply` do T04a/T04b):** apontar o domínio/`sslip.io` para o IP elástico e fazer o primeiro `setup` do painel. O executor **não** acessa o servidor.
**Fechamento:** gates do backend e do desktop · `python scripts/check_docs.py` · revisão do `security-auditor` (login obrigatório, cookie `Secure`, isenções) e do especialista em DevOps (unidade `systemd`, bootstrap) · marcar `- [x] **F6-T05**` · commit: `feat(hybrid): perfil hybrid com Caddy, login obrigatório e desktop como agente`.

---

### F6-T06 · Documentar custos após o Free Tier e o desligamento seguro da F6
**Branch:** `feat/f6-t06-costs-teardown` · **Tempo:** ~4 h (5 passos) · **Depende de:** F6-T04b
**Leia antes:** `docs/ARQUITETURA.md` §2.4 (aviso do Free Plan/Free Tier), ADR-006 e ADR-011 (de onde vem a exceção ao orçamento zero), `infra/aws/*.tf` (para listar **tudo** que existe).
**Resultado observável:** o guia `docs/guias/implantacao-aws.md` diz quanto custa e como desligar tudo sem deixar nada cobrando; há um alarme de orçamento no IaC.

> **Fatos de preço mudam.** Todo número do guia leva a **data de verificação** e o link da página oficial (`https://aws.amazon.com/pricing/`, `https://aws.amazon.com/free/`). O executor consulta a página no dia (WebFetch/WebSearch) e **escreve "a confirmar" se não conseguir**; nunca inventa valor.

**Passo 1 — Inventário de recursos (arquivo: `docs/guias/implantacao-aws.md`; ~50 min)**
Seção "O que a F6 cria": uma tabela **gerada a partir dos `.tf`** (`grep -hE '^resource' infra/aws/*.tf`), com coluna "cobra depois do Free Tier?": EC2 `t3.micro` (horas), EBS `gp3` 30 GB, **IPv4 público/Elastic IP** (cobrado por hora desde 2024; confirmar), S3 (armazenamento, requisições), ECR (> 500 MB), CloudWatch Logs (retenção 7 dias), Lambda (só acima de 400.000 GB-s e 1 M requisições), SSM *standard* (gratuito). Escreva por que **não** há RDS, NAT e KMS CMK (as três grandes armadilhas de custo).
**Verifique:** a tabela tem uma linha por tipo de recurso de `infra/aws/*.tf` (`grep -hoE '^resource "[a-z0-9_]+"' infra/aws/*.tf | sort -u | wc -l` bate com as linhas da tabela, exceto os recursos de configuração sem custo, listados à parte).

**Passo 2 — Custo mensal estimado (mesmo arquivo; ~60 min)**
Tabela de cenários (valores **em US$, com data**): (a) **dentro do Free Tier/créditos**; (b) **depois**, uso leve (1–3 produções por semana, render majoritariamente no PC); (c) **depois**, uso com Lambda perto do teto de GB-s. Mostre a **fórmula** (horas × preço + GB × preço) e o resultado, para o usuário refazer com os preços do dia. Inclua o orçamento de RAM do EC2 (1 GiB + 2 GB de swap, ARQUITETURA §2.4).
**Verifique:** cada número da tabela tem "verificado em" e link; `python scripts/check_docs.py` → consistente.

**Passo 3 — Alarme de orçamento no IaC (arquivo: `infra/aws/budget.tf`; ~50 min)**
`aws_budgets_budget` mensal (`limit_amount` por `var.monthly_budget_usd`, padrão `10`), com notificações em **50%, 80% e 100%** (real) e **100% previsto** para `var.alert_email`. (O primeiro par de orçamentos é gratuito; confirme na documentação.) Variável `alert_email` **sem valor padrão** (o usuário informa).
**Verifique:** `tofu fmt -check && tofu validate` → válido; `uv run pytest tests/unit/infra -q` → verde.

**Passo 4 — Desligamento seguro, passo a passo (mesmo guia; ~70 min)**
Seção "Desligar a F6" numerada, **tudo ação do usuário**, com o motivo e a verificação de cada item:
1. **Parar o que trabalha:** pausar a fila e esperar render/upload terminarem; no painel, desligar o modo híbrido; revogar os agentes (T01b).
2. **Último backup:** `litestream` replica até o fim (`litestream snapshots` lista); **exportar** o banco e o storage para o PC (Configurações › Backup, F2-T08) e **guardar fora da AWS**; testar a restauração local.
3. **Copiar o `terraform.tfstate`** para um lugar seguro (ele é necessário para destruir).
4. `tofu plan -destroy` (**revisar a lista**) e só então `tofu destroy`. O bucket S3 **não-vazio** impede a remoção: o guia ensina a esvaziar (`aws s3 rm --recursive`, **após** confirmar o backup) e explica que `force_destroy` está **desligado de propósito**.
5. **Itens que o `destroy` não cobre:** imagens no ECR (`force_delete` está falso: apagar antes), parâmetros do SSM criados à mão, **Elastic IP** que sobrou (IP parado cobra), volumes EBS órfãos, snapshots, grupos de logs do CloudWatch.
6. **Conferir que zerou:** Cost Explorer no dia seguinte, e a lista de recursos por região (`aws resourcegroupstaggingapi get-resources` ou o console) → vazia; manter o alarme de orçamento por mais 1 mês.
7. **Voltar ao modo desktop:** `deploy_profile=desktop`, `STORAGE_BACKEND=local`, `RENDER_BACKENDS=inline` (`.env.example`); o app continua funcionando sem a nuvem (critério da fase).
**Verifique:** o guia tem os 7 itens; nenhum comando do guia aparece fora de um bloco marcado **"Ação do usuário"** (`grep -n "tofu destroy\|aws s3 rm" docs/guias/implantacao-aws.md` → todas as linhas dentro de blocos marcados).

**Passo 5 — Fechamento (~20 min)**
Atualizar `docs/README.md` (`implantacao-aws.md` de 📝 para ✅) · `python scripts/check_docs.py` → `documentação consistente` · revisão do `platform-compliance` **não** se aplica; peça ao `security-auditor` só a seção "Desligar" (dados e chaves) · marcar `- [x] **F6-T06**` · commit: `docs(aws): custos após o Free Tier, alarme de orçamento e desligamento seguro da F6`.

---

## Divergências (revisão de 24/11/2026, `/detail-phase F6 revisar`)

| # | Divergência | Ajuste feito |
|---|---|---|
| 1 | O provedor `hashicorp/aws` está na major **6** (Context7, 24/11/2026); a ficha fixava `~> 5.0` | T04a passo 2 usa `~> 6.0` e manda ler o guia de upgrade da v6 |
| 2 | As variáveis de exemplo do T04a tinham vários argumentos num bloco de uma linha, o que o HCL não aceita (`tofu validate` falharia) | Variáveis reescritas em várias linhas |
| 3 | Storage principal no `hybrid` decidido como **local** (ver Divergência 5 da F6-1): o S3 não guarda `projects/*` nem arquivos finais | T04a passos 3 e 4 (lifecycle com 3 regras, IAM só em `render/*` e `backup/*`); T05 passo 3 (`STORAGE_BACKEND=local`, `RENDER_BACKENDS=agent,lambda,inline`) |
| 4 | `POST /api/v1/auth/setup` não existe; o cookie de sessão não tem `secure` | T05 passo 1 diz que a rota é nova, reaproveita `service.enable_login`, entra nas duas listas de isenção, e aponta o `set_cookie` em `api/v1/auth.py` |
| 5 | Nenhuma tarefa levava os dados do desktop para o painel, e a KEK não vai no backup (`kek_included` sempre falso): as credenciais chegam ilegíveis | T05 passo 6 novo: backup no desktop → `autochannel restore` no EC2 → reconectar credenciais (`credentials_need_reconnect`, F2-T14) |
| 6 | O t3.micro continua fazendo alinhamento, áudio mestre, assemble, thumbnails e o Short; só o `render.segment` sai | T05 passo 6 documenta a carga e fixa o padrão `RENDER_BACKENDS` do `hybrid` com teste |
| 7 | Arquivos reais do desktop: `vault.ts` (safeStorage), `sidecar/exec.ts` e `sidecar/supervisor.ts`, `tray.ts`/`tray-menu.ts`; tela em `frontend/src/features/settings/system/` | T05 passo 5 cita os caminhos reais |
| 8 | T04b passo 4 pede `infra/aws/files/litestream.yml` e `litestream.service`. A unidade do Litestream vive embutida em `infra/aws/files/bootstrap.sh` (`/etc/systemd/system/litestream.service`), e a configuração está em `infra/litestream/litestream.yml`, lida por `ec2.tf` | Layout real mantido: uma fonte da configuração e a unidade no bootstrap, sem arquivo `.service` separado. Os testes de `test_iac_rules.py` apontam para o arquivo real |
| 9 | T04b passo 4 pede `infra/aws/ssm.tf` com um `aws_ssm_parameter` cujo valor vem de `var.lambda_callback_secret`. Isso põe o segredo no `terraform.tfstate`, que o T06 manda guardar fora do git | O parâmetro `/auto-channel/lambda-callback-secret` é criado pelo usuário (SSM, README) e lido por `data "aws_ssm_parameter"` em `lambda.tf`. O segredo nunca entra no state |
| 8 | "Modo agente" no desktop: a ficha pedia ligado por padrão só no hybrid, mas o app desktop roda sempre no perfil `desktop`. Decisão do dono do plano: **desligado por padrão**, ativação explícita em Configurações › Sistema, porque um agente ligado sem aviso consome a máquina do usuário | Padrão `agentMode: false` em `desktop-config.ts`; T05 passo 5 |

**Estimativa:** T05 passa de 1d para ~1,2d (passo 6). A fase toda vai de ~9d para **~10,5d**.
