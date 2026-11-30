#!/bin/bash
# Bootstrap da EC2 do painel online (perfil hybrid, F6-T05). Roda como root no primeiro boot
# (user_data) e pode rodar de novo: as etapas são idempotentes.
#
# Este arquivo é um template do Terraform (templatefile): aqui, use só `$VAR` do bash, nunca a
# forma com cifrão e chaves, que o Terraform interpretaria. Não há segredo neste arquivo. A chave do cofre e o token de configuração vêm do SSM
# Parameter Store, com o papel da instância, e são gravados em /etc/autochannel.env (0600).
#
# Caddy e Litestream só são instalados com URL e SHA-256 pinados nas variáveis do Terraform,
# conferidos na página oficial de cada release. Sem eles o script para (fail closed).
set -euo pipefail
umask 022

# Valores do Terraform (não são segredos).
CADDY_URL='${caddy_url}'
CADDY_SHA256='${caddy_sha256}'
LITESTREAM_URL='${litestream_url}'
LITESTREAM_SHA256='${litestream_sha256}'
BUCKET='${bucket_name}'
REGION='${region}'
PUBLIC_DOMAIN='${public_domain}'

SSM_KEK='/auto-channel/app-master-key'
SSM_SETUP='/auto-channel/setup-token'
APP_USER='autochannel'
DATA_DIR='/var/lib/autochannel'
ENV_FILE='/etc/autochannel.env'

fail() {
  echo "bootstrap: $1" >&2
  exit 1
}

need_pinned() {
  [ -n "$1" ] && [ -n "$2" ] || fail "URL e SHA-256 pinados ausentes para $3 (variáveis do Terraform)."
}

fetch_verified() {
  # $1 = URL oficial, $2 = SHA-256 pinado, $3 = arquivo de destino
  curl -fsSL --proto '=https' --tlsv1.2 -o "$3" "$1"
  echo "$2  $3" | sha256sum -c - >/dev/null || fail "SHA-256 não confere para $3"
}

ssm_value() {
  aws ssm get-parameter --region "$REGION" --name "$1" --with-decryption \
    --query Parameter.Value --output text
}

[ "$(id -u)" -eq 0 ] || fail "rode como root."
[ -n "$PUBLIC_DOMAIN" ] || fail "public_domain vazio: informe o domínio do painel."
need_pinned "$CADDY_URL" "$CADDY_SHA256" caddy
need_pinned "$LITESTREAM_URL" "$LITESTREAM_SHA256" litestream

# 1) Atualização do sistema e swap de 2 GB (mesmo comportamento da F6-T04a).
dnf update -y
if [ ! -f /swapfile ]; then
  fallocate -l 2G /swapfile
  chmod 600 /swapfile
  mkswap /swapfile
fi
swapon /swapfile 2>/dev/null || true
grep -q '^/swapfile ' /etc/fstab || echo '/swapfile swap swap defaults 0 0' >> /etc/fstab

# 2) Usuários e pastas. A aplicação e o Caddy rodam sem privilégios.
id "$APP_USER" >/dev/null 2>&1 || useradd --system --home-dir "$DATA_DIR" --shell /sbin/nologin "$APP_USER"
id caddy >/dev/null 2>&1 || useradd --system --home-dir /var/lib/caddy --shell /sbin/nologin caddy
install -d -m 0750 -o "$APP_USER" -g "$APP_USER" "$DATA_DIR" "$DATA_DIR/data" "$DATA_DIR/storage"
install -d -m 0750 -o caddy -g caddy /var/lib/caddy
install -d -m 0755 /srv/autochannel/frontend /etc/caddy

# 3) Binários oficiais, com SHA-256 conferido antes de instalar.
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
fetch_verified "$CADDY_URL" "$CADDY_SHA256" "$work/caddy.tar.gz"
mkdir -p "$work/caddy"
tar -xzf "$work/caddy.tar.gz" -C "$work/caddy"
install -m 0755 "$work/caddy/caddy" /usr/local/bin/caddy
fetch_verified "$LITESTREAM_URL" "$LITESTREAM_SHA256" "$work/litestream.tar.gz"
mkdir -p "$work/litestream"
tar -xzf "$work/litestream.tar.gz" -C "$work/litestream"
install -m 0755 "$work/litestream/litestream" /usr/local/bin/litestream

# 4) Segredos do SSM. Vão para o arquivo de ambiente da aplicação, nunca para log.
KEK="$(ssm_value "$SSM_KEK")" || fail "parâmetro $SSM_KEK ausente no SSM."
SETUP="$(ssm_value "$SSM_SETUP")" || fail "parâmetro $SSM_SETUP ausente no SSM."
# Segredo do callback do Lambda (F6-T04b). Ausente = Lambda não configurado; não bloqueia o boot.
LAMBDA_SECRET="$(ssm_value /auto-channel/lambda-callback-secret)" || LAMBDA_SECRET=""
install -m 0600 -o root -g root /dev/null "$ENV_FILE"
# printf (e não heredoc) para o valor do segredo sair byte a byte, sem escape de barras.
printf '%s\n' \
  'DEPLOY_PROFILE=hybrid' \
  "AUTOCHANNEL_PUBLIC_HOST=$PUBLIC_DOMAIN" \
  "AC_DOMAIN=$PUBLIC_DOMAIN" \
  "APP_MASTER_KEY=$KEK" \
  "AUTOCHANNEL_SETUP_TOKEN=$SETUP" \
  "LAMBDA_CALLBACK_SECRET=$LAMBDA_SECRET" \
  'DATABASE_URL=sqlite+aiosqlite:////var/lib/autochannel/data/autochannel.db' \
  'STORAGE_ROOT=/var/lib/autochannel/storage' \
  'STORAGE_BACKEND=local' \
  "S3_BUCKET=$BUCKET" \
  'RENDER_BACKENDS=agent,inline' > "$ENV_FILE"
unset KEK SETUP LAMBDA_SECRET

# Caddy e Litestream não recebem os segredos: cada um tem só o que usa (menor privilégio).
install -m 0644 -o root -g root /dev/null /etc/caddy.env
printf '%s\n' "AC_DOMAIN=$PUBLIC_DOMAIN" > /etc/caddy.env
install -m 0644 -o root -g root /dev/null /etc/litestream.env
cat > /etc/litestream.env <<ENV
AWS_REGION=$REGION
LITESTREAM_BUCKET=$BUCKET
ENV

# 5) Arquivos de configuração (conteúdo vem do repositório, via Terraform).
cat > /etc/caddy/Caddyfile <<'CADDYFILE'
${caddyfile}
CADDYFILE

cat > /etc/litestream.yml <<'LITESTREAM_CONFIG'
${litestream_config}
LITESTREAM_CONFIG

cat > /etc/systemd/system/autochannel.service <<'UNIT_APP'
${autochannel_unit}
UNIT_APP

cat > /etc/systemd/system/caddy.service <<'UNIT_CADDY'
[Unit]
Description=Caddy: HTTPS do painel Auto-Channel
After=network-online.target
Wants=network-online.target

[Service]
User=caddy
Group=caddy
EnvironmentFile=/etc/caddy.env
Environment=XDG_DATA_HOME=/var/lib/caddy
ExecStart=/usr/local/bin/caddy run --config /etc/caddy/Caddyfile
AmbientCapabilities=CAP_NET_BIND_SERVICE
CapabilityBoundingSet=CAP_NET_BIND_SERVICE
NoNewPrivileges=true
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
UNIT_CADDY

cat > /etc/systemd/system/litestream.service <<'UNIT_LITESTREAM'
[Unit]
Description=Litestream: réplica contínua do SQLite para o S3
After=network-online.target
Wants=network-online.target

[Service]
User=autochannel
Group=autochannel
EnvironmentFile=/etc/litestream.env
ExecStart=/usr/local/bin/litestream replicate -config /etc/litestream.yml
NoNewPrivileges=true
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
UNIT_LITESTREAM

# 6) Restauração antes do app: se há backup no S3 e não há banco local, restaura; no primeiro boot
# não há backup e a opção devolve sucesso sem fazer nada.
if [ ! -f "$DATA_DIR/data/autochannel.db" ]; then
  runuser -u "$APP_USER" -- env AWS_REGION="$REGION" \
    /usr/local/bin/litestream restore -if-replica-exists \
    -o "$DATA_DIR/data/autochannel.db" "s3://$BUCKET/backup/autochannel.db" \
    || fail "restauração do backup falhou; o app não foi iniciado."
fi
chown -R "$APP_USER:$APP_USER" "$DATA_DIR"

# 7) Serviços. O app só sobe quando estiver instalado em /opt/autochannel (ação do usuário).
systemctl daemon-reload
systemctl enable caddy.service litestream.service
# Litestream precisa estar rodando desde o primeiro boot: sem ele não há backup contínuo.
systemctl restart litestream.service
systemctl is-active --quiet litestream.service || fail "litestream não está ativo após o boot."
systemctl restart caddy.service
if [ -x /opt/autochannel/venv/bin/autochannel ]; then
  systemctl enable autochannel.service
  systemctl restart autochannel.service
else
  echo "bootstrap: /opt/autochannel/venv/bin/autochannel ausente; o app ainda não foi instalado." >&2
fi
