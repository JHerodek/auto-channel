# Infraestrutura AWS (F6, opcional): OpenTofu

Esta pasta cria a parte **core** da nuvem do Auto-Channel: uma instância EC2 `t3.micro` (modo de CPU `standard`), o disco EBS criptografado, um bucket S3 de transferência com lifecycle e o IAM mínimo da instância. Não há banco gerenciado, NAT Gateway nem chave KMS do cliente.

> **Aviso de custo.** Os recursos criados aqui são **reais e cobráveis** depois do período gratuito. Antes de rodar qualquer comando de `apply`, leia [`docs/guias/implantacao-aws.md`](../../docs/guias/implantacao-aws.md) (ainda será criado na F6-T06; o link já está registrado aqui). Ele explica quanto custa e como desligar tudo sem deixar nada cobrando.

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

Se o `plan` reclamar de cota (contas novas têm limites baixos), reduza `lambda_max_concurrency` no `variables.tf`. Ela será usada pela função Lambda da F6-T04b.

## Variáveis

| Variável | Padrão | Uso |
|---|---|---|
| `region` | `us-east-1` | Região da infraestrutura |
| `project_name` | `auto-channel` | Prefixo dos nomes de recursos |
| `admin_cidr` | vazio | IP seu em CIDR para SSH (porta 22). Vazio = só Session Manager |
| `lambda_max_concurrency` | `5` | Teto de execuções simultâneas do render (F6-T04b) |

Passe valores sensíveis só por variável de ambiente `TF_VAR_*` ou pelo Parameter Store (SSM), nunca em arquivo versionado.

## Acesso à instância

Use o **Session Manager** (`aws ssm start-session --target <instance_id>`), que não exige a porta 22 aberta. A porta 22 só abre se você definir `admin_cidr` com o seu IP.

## Regras fixas

Um teste automático (`backend/tests/unit/infra/test_iac_rules.py`) falha se alguém acrescentar RDS, NAT Gateway, KMS com chave do cliente, `vpc_config`, EC2 em modo `unlimited`, porta aberta ao mundo que não seja 80 ou 443, ou permissão IAM com `*` fora das exceções previstas.

