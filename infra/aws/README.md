# Infraestrutura AWS (F6, opcional): OpenTofu

Esta pasta cria a nuvem do Auto-Channel: uma instância EC2 `t3.micro` (modo de CPU `standard`), o disco EBS criptografado, um bucket S3 de transferência com lifecycle, o IAM mínimo, o repositório ECR da imagem de render e a função Lambda de render, **fora de VPC**. O SQLite é copiado continuamente para o S3 pelo Litestream. Não há banco gerenciado, NAT Gateway nem chave KMS do cliente.

> **Aviso de custo.** Os recursos criados aqui são **reais e cobráveis** depois do período gratuito. Antes de rodar qualquer comando de `apply`, leia [`docs/guias/implantacao-aws.md`](../../docs/guias/implantacao-aws.md). Ele explica quanto custa e como desligar tudo sem deixar nada cobrando.

## Pré-requisitos

- Uma **conta AWS própria** sua, com a cobrança configurada.
- OpenTofu 1.8 ou mais recente (testado com 1.10.6) instalado no seu computador.
- **Credenciais locais**, no seu computador, com permissão para criar os recursos acima (por exemplo, um perfil do AWS CLI configurado com `aws configure --profile autochannel`). Use credenciais temporárias de um usuário ou papel seu. **Nunca** coloque chaves de acesso em arquivos deste repositório.

## Estado (`terraform.tfstate`)

O estado fica **local**, nesta pasta (`infra/aws/terraform.tfstate`), e está **fora do git** (`.gitignore`). Ele é necessário para alterar ou destruir a infraestrutura. Depois de cada `apply`, **copie o arquivo para um lugar seguro fora da AWS e fora do repositório**.

## Ordem de uso

Os comandos abaixo são **Ação do usuário**: rodam na sua máquina, com as suas credenciais.

```bash
cd infra/aws
export AWS_PROFILE=autochannel        # Ação do usuário: seu perfil local
tofu init                             # Ação do usuário: baixa o provedor hashicorp/aws ~> 6.0
tofu plan -out=plano.tfplan           # Ação do usuário: revise a lista do que será criado
tofu apply plano.tfplan               # Ação do usuário: cria recursos reais e COBRÁVEIS
tofu output                           # Ação do usuário: mostra bucket_name, public_ip, instance_id
```

Revise a saída do `plan` antes do `apply`. Deve listar algo na ordem de 15 a 20 recursos (S3 com suas configurações, IAM, grupo de segurança, EC2 e Elastic IP) e **nenhum** `aws_nat_gateway`, `aws_db_instance` ou `aws_kms_key`.

Se o `plan` reclamar de cota (contas novas têm limites baixos), reduza `lambda_max_concurrency` (a concorrência reservada da função Lambda).

## Variáveis

| Variável | Padrão | Uso |
|---|---|---|
| `region` | `us-east-1` | Região da infraestrutura |
| `project_name` | `auto-channel` | Prefixo dos nomes de recursos |
| `admin_cidr` | vazio | IP seu em CIDR para SSH (porta 22). Vazio = só Session Manager |
| `lambda_max_concurrency` | `5` | Teto de execuções simultâneas do render (F6-T04b) |
| `lambda_image_uri` | vazio | Digest da imagem no ECR (`...@sha256:...`). Vazio = fase 1; preenchido = cria a função Lambda (fase 2) |

Passe valores sensíveis só por variável de ambiente `TF_VAR_*` ou pelo Parameter Store (SSM), nunca em arquivo versionado.

## Acesso à instância

Use o **Session Manager** (`aws ssm start-session --target <instance_id>`), que não exige a porta 22 aberta. A porta 22 só abre se você definir `admin_cidr` com o seu IP.

## Regras fixas

Um teste automático (`backend/tests/unit/infra/test_iac_rules.py`) falha se alguém acrescentar RDS, NAT Gateway, KMS com chave do cliente, `vpc_config`, EC2 em modo `unlimited`, porta aberta ao mundo que não seja 80 ou 443, ou permissão IAM com `*` fora das exceções previstas.

## Estado sensível

O segredo do callback fica **dentro do `terraform.tfstate`**: o `data "aws_ssm_parameter"` com `with_decryption = true` grava o valor em texto puro no estado. Trate o arquivo de estado como segredo (ele já está fora do git) e não o copie para lugar algum sem criptografia.

## Lambda de render (F6-T04b): duas fases

A função precisa de uma imagem já enviada ao ECR, então a criação é em duas fases. Todos os comandos são **Ação do usuário**: rodam na sua máquina, com as suas credenciais, e criam recursos reais e cobráveis.

**Fase 1 (sem função):** cria o ECR, o papel da função, o grupo de logs (7 dias) e a permissão de disparo na EC2.

1. Crie o segredo do callback como parâmetro SSM `SecureString` (chave gerenciada pela AWS, sem CMK). Ele é o mesmo valor que o servidor usa para assinar o callback:
   ```bash
   aws ssm put-parameter --name /auto-channel/lambda-callback-secret --type SecureString \
     --value "$(python3 -c 'import secrets; print(secrets.token_urlsafe(48))')"
   ```
2. `tofu plan -out=plano.tfplan` e `tofu apply plano.tfplan`. Saída esperada: `ecr_repository_url`.

**Fase 2 (com a função):** envia a imagem do render e cria a função.

3. Gere a imagem a partir da raiz do repositório (`docker build -f infra/lambda-render/Dockerfile -t autochannel-lambda-render .`), faça login no ECR (`aws ecr get-login-password --region us-east-1 | docker login --username AWS --password-stdin <ecr_repository_url>`), marque e envie: `docker tag autochannel-lambda-render <ecr_repository_url>:<versao>` e `docker push <ecr_repository_url>:<versao>`.
4. Pegue o **digest** da imagem enviada (`aws ecr describe-images --repository-name auto-channel-render --query 'imageDetails[0].imageDigest'`) e aplique: `tofu apply -var lambda_image_uri=<ecr_repository_url>@sha256:<digest>`.

Regras da função: 3 GB de RAM, timeout de 900 s, **sem `vpc_config`** (fora de VPC, sem NAT), sem URL pública, sem nova tentativa automática e papel que só escreve logs (não acessa S3, SSM nem banco: as URLs são pré-assinadas pela EC2).

## Backup contínuo do SQLite (Litestream)

O arquivo `infra/litestream/litestream.yml` é o modelo de réplica para `s3://<bucket>/backup/autochannel.db`. Ele não tem credencial: o acesso vem do papel IAM da EC2, e o bucket e a região vêm do arquivo de ambiente da instância (`LITESTREAM_BUCKET`, `AWS_REGION`). O prefixo `backup/` **não tem expiração** (`s3.tf`). A unidade `systemd` e o arquivo de ambiente entram no bootstrap da F6-T05.

### Restaurar o banco

Comandos para **você** rodar na instância (não são executados pelo projeto):

```bash
sudo systemctl stop autochannel litestream
litestream restore -o /var/lib/autochannel/data/autochannel.db -integrity-check quick \
  s3://BUCKET/backup/autochannel.db
sudo systemctl start litestream autochannel
```

No primeiro *boot*, quando ainda não há backup, use `litestream restore -if-replica-exists ...` para não falhar.

**Teste de recuperação (trimestral):** restaure para um arquivo de teste (`litestream restore -o /tmp/teste.db s3://BUCKET/backup/autochannel.db`) e confira com `sqlite3 /tmp/teste.db "PRAGMA integrity_check;"`, que precisa responder `ok`.

## Primeiro boot do painel (perfil hybrid, F6-T05)

> **Ação do usuário.** Tudo abaixo cria ou altera recursos reais e cobráveis, ou usa segredos. O executor não roda `apply`, `aws` nem acessa o servidor.

1. **Parâmetros do SSM** (SecureString, chave gerenciada pela AWS), criados à mão antes do `apply`:
   - `/auto-channel/app-master-key`: a chave mestre (KEK) do cofre de credenciais. Gere com `python -c "import secrets; print(secrets.token_urlsafe(48))"`.
   - `/auto-channel/setup-token`: token de configuração de uso único, para a primeira senha do painel. Gere do mesmo jeito.
   Não grave nenhum dos dois em arquivo versionado.
2. **Binários do Caddy e do Litestream**: abra a página oficial da release de cada um, copie a URL do binário Linux amd64 e o SHA-256 publicado nela, e informe por `TF_VAR_caddy_url`, `TF_VAR_caddy_sha256`, `TF_VAR_litestream_url` e `TF_VAR_litestream_sha256`. Sem esses valores o bootstrap para antes de instalar qualquer coisa (fail closed).
3. **Domínio**: informe `TF_VAR_public_domain` (só o nome, ex.: `painel.exemplo.com`, ou `<IP>.sslip.io`). Aponte o domínio para o IP elástico (`public_ip`).
4. **Aplicação**: copie o pacote do backend para `/opt/autochannel/venv` na instância (o bootstrap não instala a aplicação). Depois rode `systemctl enable --now autochannel litestream`.
5. **Primeira senha**: `POST /api/v1/auth/setup` com `setup_token` e `password` (mínimo de 12 caracteres). A resposta traz o código de recuperação, mostrado uma vez.

O bootstrap grava `/etc/autochannel.env` (0600) a partir do SSM. Mudanças de configuração depois do primeiro boot devem ser feitas nesse arquivo, com reinício do serviço: rodar o bootstrap de novo sobrescreve o arquivo.

## Segredo do callback do Lambda (Ação do usuário)

O segredo HMAC do callback **não** vai para o OpenTofu nem para o git. Crie o parâmetro
SecureString à mão, uma vez, na sua conta (chave gerenciada pela AWS, nunca CMK):

```powershell
aws ssm put-parameter --name /auto-channel/lambda-callback-secret --type SecureString --value "<segredo gerado por você>" --region us-east-1
```

Gere o valor com `python -c "import secrets; print(secrets.token_urlsafe(48))"` e guarde-o
no seu gerenciador de senhas. O `lambda.tf` lê o parâmetro por `data "aws_ssm_parameter"`.

## Bloqueio de login no painel (perfil hybrid)

Depois de 3 senhas erradas, o login espera (5 s, 10 s, … até 15 min). Quem tem acesso ao painel
pode ficar bloqueado por um atacante que mantém as tentativas erradas. A saída é local, pelo
Session Manager (sem porta 22), e não desliga o login:

```bash
sudo bash -c 'set -a; . /etc/autochannel.env; set +a; exec runuser -u autochannel -- /opt/autochannel/venv/bin/autochannel unlock-login'
```

Esse comando zera só o contador e a espera. O código de recuperação continua sujeito à mesma espera.
Reduzir a exposição: mantenha `admin_cidr` vazio e a senha longa.

## Alarme de orçamento (F6-T06)

`budget.tf` cria o alarme mensal (padrão US$ 10) com avisos em 50%, 80% e 100% e 100% previsto.
Informe `alert_email` (sem valor padrão) e, se quiser, `monthly_budget_usd`.
