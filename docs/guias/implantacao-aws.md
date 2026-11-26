# Implantação na AWS (F6, opcional)

> **Opcional e pago depois do período gratuito.** A F6 é a única parte do Auto-Channel que cria recursos
> cobráveis. Ela é exceção ao orçamento zero (ADR-006, ADR-011). Nada aqui é ativado sem você rodar os
> comandos com a **sua** conta. Para o desktop, use [instalação do desktop](instalacao-desktop.md).

Arquitetura: `docs/ARQUITETURA.md` §2.4 (orçamento) e §8.3 (híbrido). IaC: `infra/aws/` (ver `infra/aws/README.md`).
Este guia cobre: o que a F6 cria, quanto custa, como o painel é migrado do desktop e como desligar tudo.

## 1. O que a F6 cria

A tabela sai dos arquivos `infra/aws/*.tf` (`grep -hoE '^resource "[a-z0-9_]+"' infra/aws/*.tf | sort | uniq -c`).
A coluna de cobrança é uma leitura do que cada recurso gera. Os valores estão na seção 2.

| Recurso (tipo Terraform) | Arquivo | O que é | Cobra depois do Free Tier? |
|---|---|---|---|
| `aws_instance` (`t3.micro`, `standard`) | `ec2.tf` | Painel: processo Auto-Channel, Caddy e Litestream | Sim, por hora de execução |
| `aws_ebs_volume`, via `root_block_device` (gp3, 30 GB) | `ec2.tf` | Disco do SO e do SQLite | Sim, por GB-mês |
| `aws_eip` | `ec2.tf` | IPv4 público fixo do painel | Sim, por hora de IPv4 público (inclusive parado) |
| `aws_security_group` | `ec2.tf` | Portas 80 e 443 públicas; 22 só para `admin_cidr` | Não |
| `aws_s3_bucket` (+ bloqueio público, criptografia, propriedade, lifecycle, política) | `s3.tf` | Área de troca `render/` (1 dia) e backup `backup/` | Sim, por GB-mês e por requisições |
| `aws_iam_role`, `aws_iam_role_policy`, `aws_iam_role_policy_attachment`, `aws_iam_instance_profile` | `iam.tf`, `lambda_iam.tf`, `lambda.tf` | Papéis e permissões | Não |
| `aws_ecr_repository`, `aws_ecr_lifecycle_policy` | `ecr.tf` | Imagem do render Lambda (máx. 3 versões) | Sim, acima de 500 MB de armazenamento |
| `aws_lambda_function` (só com `lambda_image_uri`) | `lambda.tf` | Render por segmento | Só acima de 400.000 GB-s e 1 milhão de requisições por mês |
| `aws_cloudwatch_log_group` (retenção 7 dias) | `lambda_iam.tf` | Logs do Lambda | Sim, por GB ingerido e armazenado |
| `aws_ssm_parameter` (`SecureString`, só com o segredo informado) | `ssm.tf` | Segredo do callback HMAC | Não (parâmetro standard, chave gerenciada pela AWS) |
| `aws_budgets_budget` | `budget.tf` | Alarme de orçamento mensal | Os primeiros orçamentos são gratuitos; a confirmar |
| `data` sources (`aws_vpc`, `aws_subnets`, `aws_ami`, `aws_caller_identity`, `aws_partition`, `aws_iam_policy_document`) | vários | Só leitura de dados da conta | Não |

**Por que não há RDS, NAT Gateway e KMS com chave do cliente.** São as três armadilhas de custo da AWS
para um projeto pequeno. Um **RDS** cobra servidor de banco 24 horas, mesmo ocioso: o SQLite no EBS com
backup no S3 faz o mesmo papel por centavos. Um **NAT Gateway** cobra por hora e por GB processado, e
seria necessário só para o Lambda sair de uma VPC: o Lambda foi desenhado **fora de VPC**. Uma **chave KMS
do cliente** cobra por chave por mês: o S3, o EBS e o SSM usam chaves gerenciadas pela AWS, sem custo
extra. Os testes em `backend/tests/unit/infra/test_iac_rules.py` impedem que essas três entrem no IaC
sem uma decisão explícita.

## 2. Custo mensal estimado

> **Preços a confirmar.** Em 26/11/2026 consultamos as páginas oficiais `aws.amazon.com/ec2/pricing/on-demand/`
> e `aws.amazon.com/s3/pricing/`. As páginas não traziam os valores por hora e por GB, então **nenhum
> número abaixo foi preenchido**. Confirme cada preço em `https://aws.amazon.com/pricing/` (ou na
> calculadora AWS Pricing Calculator) antes de decidir, e registre a data da sua consulta.

Fórmulas (substitua `P_…` pelo preço do dia):

| Item | Fórmula | Preço unitário (US$, verificado em) | Cenário (a) dentro do Free Tier/créditos | Cenário (b) depois, uso leve | Cenário (c) depois, Lambda no teto |
|---|---|---|---|---|---|
| EC2 `t3.micro` | horas no mês (≈ 730) × `P_ec2_hora` | a confirmar | 0 (coberto) | 730 × P_ec2_hora | 730 × P_ec2_hora |
| EBS gp3 30 GB | 30 × `P_ebs_gb_mes` | a confirmar | 0 (coberto) | 30 × P_ebs_gb_mes | 30 × P_ebs_gb_mes |
| IPv4 público (EIP) | 730 × `P_ipv4_hora` | a confirmar | 0 (coberto) | 730 × P_ipv4_hora | 730 × P_ipv4_hora |
| S3 (armazenamento + requisições) | GB médio × `P_s3_gb_mes` + requisições × `P_s3_req` | a confirmar | ~0 | GB médio (backup do banco, poucos MB) × P_s3_gb_mes | idem, mais o tráfego dos segmentos |
| ECR (imagem ~400 MB) | (GB − 0,5) × `P_ecr_gb_mes` se passar de 500 MB | a confirmar | 0 | 0 (abaixo de 500 MB) | 0 |
| Lambda render | (GB-s − 400.000) × `P_lambda_gbs` | a confirmar | 0 (sempre gratuito até o limite) | 0 | depende do teto de GB-s (ver nota) |
| CloudWatch Logs (retenção 7 dias) | GB ingerido × `P_logs_gb` | a confirmar | ~0 | ~0 | ~0 (confirme o volume real) |
| SSM Parameter Store (standard) | 0 | gratuito | 0 | 0 | 0 |
| **Total aproximado** | soma das linhas | **a calcular com os preços do dia** | **≈ 0 durante o período gratuito** | **EC2 + EBS + IPv4 + S3 (sem Lambda)** | **acima de (b) pelo Lambda** |

Como calcular o cenário (c): memória 3 GB (3 × tempo em segundos por execução) = GB-s. Multiplique pelo número
de segmentos no mês. O teto de concorrência é 5 (`lambda_max_concurrency`). Quanto mais segmentos,
mais GB-s. O limite gratuito do Lambda é de 400.000 GB-s por mês (e 1 milhão de requisições), conforme
`docs/ARQUITETURA.md` §2.4. Confirme esse número na página oficial e meça o consumo real no painel da AWS
após o primeiro teste.

**Orçamento de RAM do EC2 (1 GiB + 2 GB de swap, ARQUITETURA §2.4):** Caddy ~30 MB, processo Auto-Channel
~250 MB, Litestream ~20 MB, sistema operacional ~250 MB. Isso cabe com folga para API, worker e agendador.
Render de vídeo pesado **não** roda na EC2: só o segmento vai ao Lambda ou ao PC do usuário.

**Como refazer com os preços do dia:** preencha a coluna de preço unitário com o valor da página oficial
e a data da consulta. Multiplique pelas quantidades das fórmulas. Para o Lambda, use o painel de uso
gratuito da sua conta para ver o consumo em GB-s.

## 3. Alarme de orçamento

O `budget.tf` cria um orçamento mensal de US$ `monthly_budget_usd` (padrão 10) com alertas por e-mail
(`alert_email`) em 50%, 80% e 100% do valor real, e em 100% previsto. Ele avisa; **não** desliga nada.
Confirme que o e-mail foi aceito no link de confirmação que a AWS envia.

## 4. Migrar o painel a partir do desktop

O painel `hybrid` é **outra instalação**, com outro SQLite. Os projetos do desktop chegam por backup e restauração.

> **Ação do usuário (Etapa final, depois do `apply` da infraestrutura).**

1. No desktop, em **Configurações › Backup** (ou `autochannel backup` no terminal), gere o arquivo `.zip`.
2. Copie o `.zip` para a EC2 pelo **Session Manager** (sem abrir a porta 22). Com o serviço parado, restaure:

   ```bash
   sudo systemctl stop autochannel
   sudo -u autochannel /opt/autochannel/venv/bin/autochannel restore /caminho/para/backup.zip
   sudo systemctl start autochannel
   ```

3. **A KEK não vai no backup** (`backup/manifest.py`: `kek_included` é sempre falso). Por isso as credenciais
   (Gemini, OAuth das redes) chegam ilegíveis. O app sinaliza isso em `credentials_need_reconnect`
   (`GET /api/v1/system/status`). **Reconecte cada credencial no painel**, uma a uma.

**Carga da EC2 (t3.micro, 1 GiB + 2 GB de swap, CPU `standard`).** Só o `render.segment` sai da máquina:
o alinhamento (faster-whisper), o áudio mestre, a montagem (`render.assemble`), as miniaturas e o
reenquadramento do Short continuam na EC2. Publicar e agendar com o PC **desligado** funciona. Produzir um
vídeo inteiro com o PC desligado é **lento**: o tempo depende do tamanho do vídeo e do plano de CPU da máquina.

## 5. Desligar a F6

Siga os itens **na ordem**. Cada um tem o motivo e a verificação. Os itens marcados com **Ação do usuário**
são comandos que você roda com a sua conta.

1. **Parar o que trabalha.** Pause a fila e espere render e upload terminarem. No painel, desligue o modo
   híbrido e revogue os agentes (ver `docs/guias/render-agent.md`). *Verificação:* nenhum job em execução no painel.

2. **Último backup.** O Litestream replica continuamente. *Verificação:* liste os snapshots e confira a
   data do último.

   > **Ação do usuário:** no Session Manager, rode `litestream snapshots s3://BUCKET/backup/autochannel.db`.

   Depois **exporte** o banco e o storage pelo desktop (Configurações › Backup, F2-T08) e **guarde o `.zip`
   fora da AWS**. Teste a restauração localmente antes de seguir.

3. **Copie o `terraform.tfstate`** para um lugar seguro (cofre, disco pessoal). Ele é necessário para destruir
   a infraestrutura. Sem ele, o destroy precisa ser feito pelo console.

4. **Planeje e destrua.** Revise a lista antes.

   > **Ação do usuário:**
   >
   > ```bash
   > cd infra/aws
   > tofu plan -destroy -out=destruir.tfplan   # revise a lista: só os recursos da seção 1
   > tofu apply destruir.tfplan                # cria a remoção real; confirme antes
   > ```

   O bucket S3 **não-vazio** impede a remoção. Esvazie-o **só depois de confirmar o backup do passo 2**:

   > **Ação do usuário:** `aws s3 rm s3://BUCKET --recursive` (apaga todos os objetos do bucket; não é reversível).

   O `force_destroy` está **desligado de propósito**: sem ele, o Terraform não apaga um bucket com dados sem
   que você esvazie antes.

5. **Itens que o `destroy` não cobre.** Confira um a um:
   - **Imagens no ECR:** `force_delete` está falso. Apague as imagens antes (console ou `aws ecr batch-delete-image`).
     *Ação do usuário.*
   - **Parâmetros do SSM criados à mão** (`/auto-channel/app-master-key`, `/auto-channel/setup-token`): apague.
     *Ação do usuário.*
   - **Elastic IP que sobrou:** IP parado cobra. Confirme que a EIP foi liberada.
   - **Volumes EBS órfãos e snapshots** criados pelo console.
   - **Grupos de logs do CloudWatch** (o do Lambda tem retenção de 7 dias, mas os de outros serviços não).

6. **Conferir que zerou.** No dia seguinte, veja o Cost Explorer e a lista de recursos por região.
   *Ação do usuário:* `aws resourcegroupstaggingapi get-resources --region us-east-1` deve retornar vazio.
   Mantenha o alarme de orçamento por mais um mês.

7. **Voltar ao modo desktop.** Em `.env`: `DEPLOY_PROFILE=desktop`, `STORAGE_BACKEND=local`, `RENDER_BACKENDS=inline`
   (`.env.example`). O app continua funcionando sem a nuvem, que é o critério de saída da fase.

## 6. Ações do usuário, resumo

| Ação | Quando | Custo |
|---|---|---|
| `tofu init`, `plan`, `apply` da infraestrutura | Primeiro uso da F6 | Começa a cobrar |
| Gerar o segredo do callback e os parâmetros do SSM | Antes do `apply` | Não cobra |
| `docker push` da imagem do render e `apply` com `lambda_image_uri` | Depois do primeiro `apply` | Armazenamento do ECR |
| Apontar o domínio ou `sslip.io` para `public_ip` e fazer o primeiro `setup` | Depois do boot | Não cobra |
| Migrar o painel (seção 4) | Uma vez | Não cobra |
| Desligar a F6 (seção 5) | Quando parar | Zera a cobrança |

Todos os passos com comandos que criam, alteram ou apagam recursos reais são do usuário. O executor do projeto
não roda `tofu plan`, `tofu apply`, `tofu destroy`, `aws` nem `docker push`.
