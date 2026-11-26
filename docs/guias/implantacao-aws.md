# Implantação na AWS (F6, opcional): custos e desligamento

> **Opcional e cobrável.** O painel online (perfil `hybrid`) e o render no Lambda só existem se você ativar a F6. Tudo o que está aqui cria **recursos reais na sua conta AWS**, com cobrança depois do período gratuito. O projeto nunca roda `tofu plan`, `tofu apply`, `tofu destroy`, `aws ...` nem `docker push`: todo comando deste guia é **Ação do usuário**, executado na sua máquina com as suas credenciais.
>
> **Inventário verificado em 26/11/2026** nos arquivos `infra/aws/*.tf`. **Preços não confirmados online em 26/11/2026**: a página oficial da AWS não estava acessível no ambiente em que este guia foi escrito. Os valores da seção 3 são estimativas a revisar com as páginas oficiais, na data em que você for decidir.

Referências: [ARQUITETURA §2.4](../ARQUITETURA.md) (orçamento da AWS) · [ADR-006 e ADR-011](../ARQUITETURA.md) (de onde vem a exceção ao orçamento zero) · [infra/aws/README.md](../../infra/aws/README.md) (ordem de uso dos comandos).

---

## 1. Pré-requisitos

- **Conta AWS sua**, com a cobrança configurada. Recomendado: um alarme de orçamento criado pelo console de Budgets, até que o alarme do IaC exista (ver seção 8).
- **OpenTofu** 1.8 ou mais recente (testado com 1.10.6) e **AWS CLI v2**.
- **Perfil local** do AWS CLI, por exemplo `aws configure --profile autochannel`, com credenciais temporárias de um usuário ou papel seu. **Nunca** coloque chaves de acesso em arquivos deste repositório.
- **Região** `us-east-1` (padrão de `infra/aws/variables.tf`).
- **Parâmetros do SSM criados à mão antes do `apply`** (SecureString, chave gerenciada pela AWS): `/auto-channel/app-master-key` e `/auto-channel/setup-token` (perfil `hybrid`) e `/auto-channel/lambda-callback-secret` (função Lambda, fase 2). Nenhum deles vai para arquivo versionado.
- **Binários do Caddy e do Litestream** com URL oficial e SHA-256 conferidos na página de cada release, informados por `TF_VAR_caddy_url`, `TF_VAR_caddy_sha256`, `TF_VAR_litestream_url` e `TF_VAR_litestream_sha256`. Sem eles, o bootstrap para antes de instalar qualquer coisa.

---

## 2. O que a F6 cria

### 2.1 Recursos do OpenTofu (`infra/aws/*.tf`)

Uma linha por tipo de recurso (20 tipos, gerados a partir de `grep -hoE '^resource' infra/aws/*.tf`).

| Tipo de recurso | Arquivo | Para quê | Cobra depois do Free Tier? |
|---|---|---|---|
| `aws_instance` | `ec2.tf` | Instância do painel, `t3.micro` em modo `standard` | **Sim**, por hora de execução |
| `aws_eip` | `ec2.tf` | Elastic IP (IPv4 fixo do painel) | **Sim**, por hora, inclusive associado (IPv4 público) |
| `aws_security_group` | `ec2.tf` | Grupo de segurança do painel | Não |
| `aws_vpc_security_group_ingress_rule` | `ec2.tf` | Entradas 80 e 443 (público) e 22 (só `admin_cidr`) | Não |
| `aws_vpc_security_group_egress_rule` | `ec2.tf` | Saída liberada | Só a transferência de dados para fora, acima da franquia |
| `aws_ecr_repository` | `ecr.tf` | Imagem do render do Lambda (tags imutáveis) | **Sim**, acima de 500 MB de armazenamento (Free Tier) |
| `aws_ecr_lifecycle_policy` | `ecr.tf` | Mantém só as 3 imagens mais recentes | Não |
| `aws_iam_role` | `iam.tf`, `lambda_iam.tf` | Papéis da EC2 e da função Lambda | Não |
| `aws_iam_role_policy` | `iam.tf`, `lambda_iam.tf` | Políticas em linha (S3 de `render/` e `backup/`, SSM do projeto, invocação, logs) | Não |
| `aws_iam_role_policy_attachment` | `iam.tf` | Session Manager (sem porta 22) | Não |
| `aws_iam_instance_profile` | `iam.tf` | Liga o papel à instância | Não |
| `aws_lambda_function` | `lambda.tf` | Render por segmento, 3072 MB, 900 s, concorrência 5 | **Não**, dentro do *always free* (400.000 GB-s e 1 M de requisições por mês). O armazenamento efêmero acima de 512 MB **é cobrado** (seção 3.5) |
| `aws_lambda_function_event_invoke_config` | `lambda.tf` | Sem novas tentativas automáticas | Não |
| `aws_cloudwatch_log_group` | `lambda_iam.tf` | Logs da função, com retenção de 7 dias | **Sim**, pouco: ingestão e armazenamento de logs |
| `aws_s3_bucket` | `s3.tf` | Bucket de transferência (`render/` e `backup/`) | Sem custo próprio; cobram o armazenamento e as requisições |
| `aws_s3_bucket_public_access_block` | `s3.tf` | Bloqueio total de acesso público | Não |
| `aws_s3_bucket_ownership_controls` | `s3.tf` | `BucketOwnerEnforced` | Não |
| `aws_s3_bucket_server_side_encryption_configuration` | `s3.tf` | Criptografia SSE-S3 (`AES256`, sem chave do cliente) | Não |
| `aws_s3_bucket_lifecycle_configuration` | `s3.tf` | `render/` e intermediários expiram em 1 dia; `backup/` não expira | Não |
| `aws_s3_bucket_policy` | `s3.tf` | Nega tráfego sem TLS | Não |

**Fora do IaC** (não aparecem no `destroy` se criados à mão): os três parâmetros do SSM listados na seção 1 (SSM *standard* é gratuito) e os dados lidos com `data` (busca de VPC, sub-rede, AMI, identidade da conta), que não cobram.

### 2.2 Por que não há RDS, NAT Gateway nem KMS com chave do cliente

Estas são as três grandes armadilhas de custo, e o IaC **não** as cria. O teste `backend/tests/unit/infra/test_iac_rules.py` falha se alguém acrescentar qualquer uma delas.

- **RDS:** cobra por hora da instância e pelo armazenamento. O banco é SQLite no EBS, com backup contínuo no S3 (Litestream), o que dispensa um servidor de banco.
- **NAT Gateway:** cerca de US$ 32 por mês fora do Free Tier, mais a transferência de dados (ARQUITETURA §2.4). A função Lambda roda **fora de VPC**, então não precisa de NAT.
- **KMS com chave do cliente (CMK):** cerca de US$ 1 por chave por mês, mais as chamadas. A criptografia gerenciada pela AWS (SSE-S3 e as chaves padrão do EBS e do ECR) não tem essa cobrança.

---

## 3. Custos após o Free Tier

### 3.1 O que é gratuito e por quanto tempo

Conforme ARQUITETURA §2.4 (não confirmado online em 26/11/2026):

- **Contas criadas a partir de 15/07/2025:** Free Plan baseado em créditos (até US$ 200, por 6 meses ou até os créditos acabarem). O consumo dos recursos abaixo é debitado desse crédito.
- **Contas mais antigas:** Free Tier clássico de 12 meses (EC2, EBS, S3, ECR e 750 h/mês de IPv4 público).
- **Sempre gratuito:** só o Lambda (400.000 GB-s e 1 M de requisições por mês) e o CloudFront.

### 3.2 Fontes oficiais e situação dos valores

| Item | Fonte oficial | Verificado em | Situação |
|---|---|---|---|
| Free Plan e Free Tier | <https://aws.amazon.com/free/> | não confirmado online em 26/11/2026 | Regras da ARQUITETURA §2.4 |
| Preços gerais e calculadora | <https://aws.amazon.com/pricing/> | não confirmado online em 26/11/2026 | Página de referência |
| Preços de cada serviço | página de preços do serviço, a partir de <https://aws.amazon.com/pricing/> | não confirmado online em 26/11/2026 | Valores da seção 3.3 são **premissas**, não confirmadas |

**Premissas de estimativa** (valores de referência, **não conferidos** online em 26/11/2026, região `us-east-1`, mês de 730 horas): instância `t3.micro` Linux, US$ 0,0104 por hora; EBS gp3, US$ 0,08 por GB-mês; IPv4 público, US$ 0,005 por hora; S3 Standard, US$ 0,023 por GB-mês e US$ 0,005 por 1.000 requisições PUT; ECR, US$ 0,10 por GB-mês; Lambda x86, US$ 0,0000166667 por GB-s; armazenamento efêmero do Lambda acima de 512 MB, US$ 0,0000000309 por GB-s; logs do CloudWatch, US$ 0,50 por GB ingerido. **Revise cada um** na página oficial antes de usar.

### 3.3 Fórmulas

Custo mensal = soma de:

- **EC2:** horas × preço por hora (730 h no mês).
- **EBS:** GB do volume × preço por GB-mês (30 GB).
- **IPv4 público (Elastic IP):** horas × preço por hora (730 h no mês).
- **S3:** GB armazenados × preço por GB-mês + requisições ÷ 1.000 × preço por 1.000 requisições. As requisições do Litestream dependem do volume de escrita do banco: **meça na fatura** antes de confiar na estimativa.
- **ECR:** (GB armazenados − 0,5) × preço por GB-mês (o Free Tier cobre 500 MB), se for maior que zero.
- **Lambda:** max(0; GB-s − 400.000) × preço por GB-s + max(0; requisições − 1.000.000) × preço por requisição. O armazenamento efêmero: (2048 − 512) MB ÷ 1024 × GB-s × preço do efêmero.
- **CloudWatch Logs:** GB ingeridos × preço por GB (retenção de 7 dias, armazenamento desprezível).

### 3.4 Cenários (US$ por mês, estimativa a revisar)

| Cenário | Premissas | Cálculo | Resultado estimado |
|---|---|---|---|
| **(a) Dentro do Free Tier ou dos créditos** | Conta no Free Tier clássico ou no Free Plan; uso dentro dos limites | EC2 730 h ≤ 750 h; IPv4 730 h ≤ 750 h; EBS 30 GB ≤ 30 GB; S3 ≤ 5 GB; ECR 0,5 GB (cobrança de 0,05 se passar de 500 MB) | **US$ 0** no Free Tier clássico. No Free Plan, o consumo sai do crédito de US$ 200: cerca de US$ 14 por mês, portanto cerca de US$ 86 em 6 meses, se as premissas estiverem certas |
| **(b) Depois do Free Tier, uso leve** | 1 a 3 produções por semana; render feito principalmente no PC | EC2 730 × 0,0104 = 7,59; EBS 30 × 0,08 = 2,40; IPv4 730 × 0,005 = 3,65; S3 2 GB × 0,023 + margem de requisições 0,50 = 0,55; ECR 1 GB: (1 − 0,5) × 0,10 = 0,05; logs 0,05; Lambda 0 | **≈ US$ 14 por mês** (faixa de US$ 13 a 16, por preço e requisições) |
| **(c) Depois do Free Tier, Lambda perto do teto** | Teto padrão de 300.000 GB-s por mês (`render.lambda_monthly_gb_s`) | Lambda: 300.000 < 400.000, portanto 0; efêmero: 1,5 × 300.000 × 0,0000000309 ≈ 0,01 | **≈ US$ 14 por mês**. Se o teto for elevado para 1.000.000 GB-s, somar (1.000.000 − 400.000) × 0,0000166667 ≈ 10,00 (total ≈ US$ 24) |

**Consequência prática:** o painel 24/7 (EC2, EBS e IPv4) é quase todo o custo. O Lambda é praticamente de graça dentro do teto padrão. Para ter custo perto de zero depois do Free Tier, a única alternativa é **desligar a F6** (seção 5).

### 3.5 Pendência: armazenamento efêmero do Lambda

`infra/aws/lambda.tf` define `ephemeral_storage { size = 2048 }`. Pela regra da AWS, o armazenamento efêmero acima de 512 MB é cobrado por GB-s, mesmo dentro do *always free* de GB-s. Com 1.536 MB acima do incluso, o custo é pequeno (seção 3.4), mas **não é zero**. Pendência registrada na F6-T04b: confirmar o preço na página oficial e decidir se o valor deve voltar a 512 MB. O ajuste fica para uma tarefa própria, não para este guia.

### 3.6 Orçamento de RAM do EC2

A `t3.micro` tem 1 GiB de RAM e o bootstrap cria 2 GB de swap. O orçamento previsto (ARQUITETURA §2.4) é: Caddy ~30 MB · processo Auto-Channel ~250 MB · Litestream ~20 MB · sistema operacional ~250 MB. Na instância continuam o alinhamento, o áudio mestre, a montagem, as miniaturas e o Short; só o render por segmento vai ao Lambda (plano, F6-T05, divergência 6).

---

## 4. Verificação de custo antes e depois

Ação do usuário, no console de cobrança da AWS: ao implantar, confira a previsão do mês. Depois de cada etapa de desligamento (seção 5), confira no dia seguinte se o consumo parou de crescer.

---

## 5. Desligar a F6 (passo a passo)

> **Ordem importa.** O bucket e as imagens do ECR precisam estar vazios antes do `destroy`, e o bucket só pode ser esvaziado **depois** de o backup estar guardado fora da AWS. O `force_destroy` do bucket e o `force_delete` do ECR estão **desligados de propósito**: um repositório ou bucket com dados não é apagado por engano.

### Passo 1. Parar o que trabalha

**Ação do usuário**, no painel e no app desktop:

1. Pause a fila e espere terminar o render e os uploads em andamento.
2. No painel, desligue o modo híbrido, para que o desktop deixe de depender da nuvem.
3. Revogue os agentes de render do desktop (F6-T01b).

Verificação: a tela da fila não mostra job em andamento e o agente aparece como revogado.

### Passo 2. Último backup, guardado fora da AWS

**Ação do usuário.** Primeiro, confira a réplica contínua do banco na nuvem:

```bash
# Ação do usuário: lista os snapshots da réplica do Litestream (a data do último deve ser recente)
litestream snapshots s3://NOME_DO_BUCKET/backup/autochannel.db
```

Depois, **exporte o banco e o storage** pelo painel (Configurações › Backup, F2-T08) para um arquivo `.zip` no seu PC, e guarde-o **fora da AWS**. Por fim, teste a restauração num lugar vazio do seu PC:

```bash
# Ação do usuário: restaura o backup numa pasta de teste (nunca na pasta de dados em uso)
autochannel restore <arquivo.zip> --data-dir <pasta-de-teste>
sqlite3 <pasta-de-teste>/autochannel.db "PRAGMA integrity_check;"   # Ação do usuário: deve responder ok
```

Verificação: a restauração termina sem erro e o `integrity_check` responde `ok`. Se não responder, **não avance**.

### Passo 3. Copiar o `terraform.tfstate`

**Ação do usuário.** O estado é necessário para destruir a infraestrutura, e ele fica só nesta pasta:

```bash
# Ação do usuário: copia o estado para fora do repositório e fora da AWS
cp infra/aws/terraform.tfstate <destino-seguro>/
```

Atenção: o estado contém em texto puro o valor do segredo do callback (`data "aws_ssm_parameter"` com `with_decryption = true`). Guarde a cópia **cifrada** (por exemplo, em um cofre de senhas ou em um volume criptografado).

### Passo 4. Esvaziar e destruir

**Ação do usuário.** Antes do `destroy`, faça as duas esvaziadas:

```bash
# Ação do usuário: apaga TODOS os objetos do bucket (o bucket não tem versionamento: não há como desfazer)
aws s3 rm s3://NOME_DO_BUCKET --recursive --profile autochannel
```

E apague as imagens do ECR, conforme o passo 5.1. Só então revise a lista do que será destruído e destrua:

```bash
cd infra/aws
# Ação do usuário: mostra o que será destruído, sem destruir nada
tofu plan -destroy -out=destruir.tfplan
# Ação do usuário: confira a lista (os 20 tipos da seção 2.1, e nada além disso)
tofu destroy
```

Se o `destroy` falhar com o bucket ou o repositório ECR "não vazio", é o bloqueio de propósito: esvazie-os e rode de novo. Não troque `force_destroy` nem `force_delete` para contornar.

Verificação: o `tofu destroy` termina com `Destroy complete!` e a lista não traz nenhum recurso que você não reconheça.

### Passo 5. Itens que o `destroy` não cobre

**Ação do usuário.** Estes itens precisam de conferência manual, porque não estão no estado do IaC ou exigem ordem própria.

**5.1 Imagens no ECR (antes do passo 4).** O repositório não é removido com imagens dentro. Se a lista vier vazia (`[]`), pule este comando:

```bash
# Ação do usuário: apaga as imagens do repositório de render
aws ecr batch-delete-image --repository-name auto-channel-render --profile autochannel \
  --image-ids "$(aws ecr list-images --repository-name auto-channel-render --profile autochannel --query 'imageIds' --output json)"
```

**5.2 Parâmetros do SSM criados à mão.** Estes três não estão no estado e sobrevivem ao `destroy`. Apague-os **só depois de confirmar** que o desktop ainda abre as credenciais dele. A chave mestre (`app-master-key`) não vai para o backup (`kek_included` é sempre falso), e sem ela a cópia da nuvem não abre credenciais.

```bash
# Ação do usuário: remove os segredos de infraestrutura do projeto
aws ssm delete-parameter --name /auto-channel/app-master-key --profile autochannel
aws ssm delete-parameter --name /auto-channel/setup-token --profile autochannel
aws ssm delete-parameter --name /auto-channel/lambda-callback-secret --profile autochannel
```

**5.3 Elastic IP.** O `destroy` remove o `aws_eip` do IaC. Um IP criado ou associado à mão continua cobrando por hora. Confira no console do EC2, em **Endereços IP elásticos**, que a lista da região está vazia.

**5.4 Volumes EBS órfãos.** O disco raiz é apagado com a instância (`delete_on_termination = true`). Um volume criado à mão e desassociado continua cobrando. Confira em **Volumes**, na região.

**5.5 Snapshots de EBS.** O IaC não cria snapshots, mas se você criou algum (à mão ou por política), apague-o: snapshot também cobra por GB-mês.

**5.6 Grupos de logs do CloudWatch.** O grupo `/aws/lambda/auto-channel-render` está no estado e sai com o `destroy`. Confira em **CloudWatch › Grupos de logs** se não sobrou outro grupo do projeto.

Verificação: os itens 5.1 a 5.6 conferidos, um por um, no console ou no comando.

### Passo 6. Conferir que zerou

**Ação do usuário.**

1. **No dia seguinte**, abra o **Cost Explorer** e confira que o custo diário dos serviços do projeto (EC2, EC2 Other/EBS, IPv4 público, S3, ECR, Lambda e CloudWatch) parou de crescer.
2. **Recursos por região:**

```bash
# Ação do usuário: lista os recursos com tag na região (só cobre o que tem tag; complete pelo console)
aws resourcegroupstaggingapi get-resources --region us-east-1 --profile autochannel
```

   O IaC só marca a instância e o Elastic IP com tag, então esta lista **não é completa**. Complete a conferência pelo console, em S3, ECR, Lambda, CloudWatch Logs, EC2 (instâncias, volumes, IPs elásticos) e Systems Manager (parâmetros).
3. Se você criou um alarme de orçamento pelo console, **mantenha-o por mais um mês**.

Verificação: a lista com tag vem vazia e o console de cada serviço mostra zero recurso do projeto.

### Passo 7. Voltar ao modo desktop

**Ação do usuário.** Ajuste o `.env` da instalação local (modelo em `.env.example`) para o perfil desktop, sem a nuvem:

```bash
DEPLOY_PROFILE=desktop
STORAGE_BACKEND=local
RENDER_BACKENDS=inline
```

Verificação: o app abre sem a nuvem, sem pedir login de painel online, e uma produção de teste renderiza localmente (`inline`).

---

## 6. Migração de dados

> **Procedimento não testado na instância.** Os passos abaixo seguem o desenho da F6-T04b e da F6-T05. Antes de depender deles, teste com um backup de teste. Tudo abaixo é **Ação do usuário**.

### 6.1 Do desktop para a instância

1. No desktop, exporte o backup `.zip` (Configurações › Backup).
2. Envie o `.zip` ao bucket **pelo prefixo `render/`**, que expira em 1 dia. Não use `backup/`: esse prefixo é da réplica do Litestream e não tem expiração.

   ```bash
   # Ação do usuário: envio do seu PC
   aws s3 cp <arquivo.zip> s3://NOME_DO_BUCKET/render/migracao/backup.zip --profile autochannel
   ```

3. Na instância, pelo Session Manager (`aws ssm start-session --target <instance_id>`), pare o painel, copie o `.zip` e restaure:

   ```bash
   # Ação do usuário, na instância: para o painel antes de restaurar
   sudo systemctl stop autochannel
   aws s3 cp s3://NOME_DO_BUCKET/render/migracao/backup.zip /var/lib/autochannel/backup.zip
   sudo -u autochannel bash -c 'set -a; . /etc/autochannel.env; set +a; /opt/autochannel/venv/bin/autochannel restore /var/lib/autochannel/backup.zip --data-dir /var/lib/autochannel/data'
   sudo systemctl start autochannel
   ```

   Antes de rodar o `restore`, confira que o caminho do storage restaurado coincide com o `STORAGE_ROOT` do `/etc/autochannel.env` (ver seção 8).

4. **Reconecte as credenciais.** O backup não leva a chave mestre. Depois da restauração, as credenciais aparecem como "precisa reconectar" (`credentials_need_reconnect`, F2-T14): reconecte-as na tela de credenciais do painel.
5. Apague o `.zip` de migração do bucket, mesmo que a expiração de 1 dia o remova depois: `aws s3 rm s3://NOME_DO_BUCKET/render/migracao/backup.zip --profile autochannel`.

### 6.2 Restaurar o banco a partir da réplica do Litestream

Use este caminho quando a instância ou o EBS se perderem. Comandos **para você rodar na instância**:

```bash
# Ação do usuário, na instância: para o painel e a réplica antes de restaurar
sudo systemctl stop autochannel litestream
litestream restore -o /var/lib/autochannel/data/autochannel.db -integrity-check quick \
  s3://NOME_DO_BUCKET/backup/autochannel.db
sudo systemctl start litestream autochannel
```

Na primeira vez, quando ainda não existe backup, use `litestream restore -if-replica-exists ...` para não falhar.

**Teste de recuperação (trimestral):** restaure para um arquivo de teste e confira a integridade. Deve responder `ok`:

```bash
# Ação do usuário, na instância: restaura num arquivo de teste (nunca sobre o banco em uso)
litestream restore -o /var/lib/autochannel/teste.db s3://NOME_DO_BUCKET/backup/autochannel.db
sqlite3 /var/lib/autochannel/teste.db "PRAGMA integrity_check;"
```

---

## 7. Ações do usuário pendentes

Tudo abaixo cria ou altera recursos reais, ou usa segredos. O projeto não executa nenhum destes passos.

- **Restauração** do banco a partir do backup ou do Litestream (seção 6).
- **Primeiro `tofu plan`** e depois `tofu apply`, com as suas credenciais, seguindo [infra/aws/README.md](../../infra/aws/README.md).
- **Criação dos parâmetros do SSM** (seção 1), antes do `apply`.
- **Primeira senha do painel** (`POST /api/v1/auth/setup`, com o token de configuração), no primeiro boot.
- **Conferência dos preços** na página oficial da AWS (seção 3.2).

---

## 8. Pendências conhecidas

- **Preços não confirmados online em 26/11/2026.** A seção 3 usa premissas de referência, marcadas como tais. Refaça as contas com os valores oficiais do dia em que for decidir.
- **Alarme de orçamento no IaC ainda não existe.** A ficha da F6-T06 (passo 3) prevê `infra/aws/budget.tf`, com `aws_budgets_budget` e notificações em 50%, 80% e 100%. Ele não foi criado nesta entrega, que é só de documentação. Até lá, crie o alarme pelo console de Budgets.
- **Armazenamento efêmero do Lambda** em 2048 MB, cobrado acima de 512 MB (seção 3.5).
- **Caminho do storage na restauração.** O `autochannel restore` grava o storage em `<data-dir>/storage`, enquanto o bootstrap grava `STORAGE_ROOT=/var/lib/autochannel/storage` em `/etc/autochannel.env`. Confirme que coincidem antes de restaurar na instância.
