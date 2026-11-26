#!/bin/bash
# Bootstrap do EC2 do painel (perfil hybrid, F6-T05). Renderizado pelo templatefile() do ec2.tf.
# Idempotente: pode rodar de novo sem estragar nada.
#
# Regras: nenhum segredo neste arquivo. KEK e setup token saem do SSM Parameter Store
# (criados à mão pelo usuário) e vão para /etc/autochannel.env com permissão 0600.
# Binários: só releases oficiais, com SHA-256 fixado nas variáveis do ec2.tf.
# Nunca use "curl | bash".
#
# Atenção ao templatefile: aqui só valem as variáveis de template do ec2.tf (chaves e cifrão).
# Variáveis do shell são escritas sem chaves ($VAR), para não colidir.

set -euo pipefail
exec > >(tee -a /var/log/autochannel-bootstrap.log) 2>&1
echo "bootstrap: início $(date -u +%Y-%m-%dT%H:%M:%SZ)"

BUCKET="${bucket_name}"
REGION="${region}"
AC_DOMAIN="${ac_domain}"
CADDY_VERSION="${caddy_version}"
CADDY_SHA256="${caddy_sha256}"
LITESTREAM_VERSION="${litestream_version}"
LITESTREAM_SHA256="${litestream_sha256}"
export AWS_REGION="$REGION"

# --- 0) Pré-condições: o domínio precisa estar definido (Caddy emite o certificado para ele).
if [ -z "$AC_DOMAIN" ]; then
  echo "ERRO: variável ac_domain vazia. Defina ac_domain (domínio ou <IP>.sslip.io) e aplique de novo." >&2
  exit 1
fi

# --- 1) Swap de 2 GB (t3.micro tem 1 GiB de RAM).
if [ ! -f /swapfile ]; then
  fallocate -l 2G /swapfile
  chmod 600 /swapfile
  mkswap /swapfile
fi
swapon /swapfile 2>/dev/null || true
grep -q '^/swapfile ' /etc/fstab || echo '/swapfile swap swap defaults 0 0' >> /etc/fstab

# --- 2) Usuários e pastas.
id -u autochannel >/dev/null 2>&1 || useradd --system --home-dir /var/lib/autochannel --shell /sbin/nologin autochannel
id -u caddy >/dev/null 2>&1 || useradd --system --home-dir /var/lib/caddy --shell /sbin/nologin caddy
mkdir -p /var/lib/autochannel/data /opt/autochannel /etc/caddy /etc/litestream
chown -R autochannel:autochannel /var/lib/autochannel

# --- 3) Binários oficiais com SHA-256 conferido.
# Uso: verify_and_install <url> <sha256> <membro no tar.gz> <destino>
verify_and_install() {
  local url="$1" sha="$2" member="$3" dest="$4" tmp
  if [ -z "$sha" ]; then
    echo "ERRO: SHA-256 vazio para $dest. Confirme o hash na página oficial de release (TODO F6-T05)." >&2
    exit 1
  fi
  tmp="$(mktemp -d)"
  curl -fsSL -o "$tmp/pkg.tar.gz" "$url"
  echo "$sha  $tmp/pkg.tar.gz" | sha256sum -c -
  tar -xzf "$tmp/pkg.tar.gz" -C "$tmp" "$member"
  install -m 0755 "$tmp/$member" "$dest"
  rm -rf "$tmp"
}

CADDY_TAR="caddy_${caddy_version}_linux_amd64.tar.gz"
LITESTREAM_TAR="litestream-v${litestream_version}-linux-amd64.tar.gz"
if [ ! -x /usr/bin/caddy ]; then
  verify_and_install \
    "https://github.com/caddyserver/caddy/releases/download/v$CADDY_VERSION/$CADDY_TAR" \
    "$CADDY_SHA256" caddy /usr/bin/caddy
fi
if [ ! -x /usr/bin/litestream ]; then
  # Nome do asset a confirmar na release oficial (TODO F6-T05), junto com o SHA-256.
  verify_and_install \
    "https://github.com/benbjohnson/litestream/releases/download/v$LITESTREAM_VERSION/$LITESTREAM_TAR" \
    "$LITESTREAM_SHA256" litestream /usr/bin/litestream
fi

# --- 4) Segredos do SSM para /etc/autochannel.env (0600, root).
umask 077
KEK="$(aws ssm get-parameter --region "$REGION" --name /auto-channel/app-master-key \
  --with-decryption --query Parameter.Value --output text)"
SETUP_TOKEN="$(aws ssm get-parameter --region "$REGION" --name /auto-channel/setup-token \
  --with-decryption --query Parameter.Value --output text)"

ENV_TMP="$(mktemp /etc/autochannel.env.XXXXXX)"
{
  echo "DEPLOY_PROFILE=hybrid"
  echo "AUTOCHANNEL_PUBLIC_HOST=$AC_DOMAIN"
  echo "AC_DOMAIN=$AC_DOMAIN"
  echo "AUTOCHANNEL_PORT=8000"
  echo "AUTOCHANNEL_DATA_DIR=/var/lib/autochannel/data"
  echo "DATABASE_URL=sqlite+aiosqlite:////var/lib/autochannel/data/autochannel.db"
  echo "STORAGE_BACKEND=local"
  echo "RENDER_BACKENDS=agent,lambda,inline"
  echo "S3_BUCKET=$BUCKET"
  echo "BUCKET=$BUCKET"
  echo "AWS_REGION=$REGION"
  echo "APP_MASTER_KEY=$KEK"
  echo "AUTOCHANNEL_SETUP_TOKEN=$SETUP_TOKEN"
} > "$ENV_TMP"
chown root:root "$ENV_TMP"
chmod 0600 "$ENV_TMP"
mv -f "$ENV_TMP" /etc/autochannel.env
unset KEK SETUP_TOKEN

# --- 5) Configurações e unidades systemd (conteúdo vem do repositório via templatefile).
cat > /etc/caddy/Caddyfile <<'AC_CADDYFILE'
${caddyfile}
AC_CADDYFILE

cat > /etc/litestream.yml <<'AC_LITESTREAM_YML'
${litestream_config}
AC_LITESTREAM_YML

cat > /etc/systemd/system/litestream.service <<'AC_LITESTREAM_UNIT'
${litestream_unit}
AC_LITESTREAM_UNIT

cat > /etc/systemd/system/autochannel.service <<'AC_APP_UNIT'
${service_unit}
AC_APP_UNIT

cat > /etc/systemd/system/caddy.service <<'AC_CADDY_UNIT'
[Unit]
Description=Caddy (HTTPS do painel Auto-Channel)
After=network-online.target
Wants=network-online.target

[Service]
User=caddy
Group=caddy
EnvironmentFile=/etc/autochannel.env
Environment=XDG_DATA_HOME=/var/lib/caddy
StateDirectory=caddy
ExecStart=/usr/bin/caddy run --environ --config /etc/caddy/Caddyfile
ExecReload=/usr/bin/caddy reload --config /etc/caddy/Caddyfile
AmbientCapabilities=CAP_NET_BIND_SERVICE
NoNewPrivileges=true
Restart=always

[Install]
WantedBy=multi-user.target
AC_CADDY_UNIT

chmod 0644 /etc/caddy/Caddyfile /etc/litestream.yml /etc/systemd/system/*.service
systemctl daemon-reload

# --- 6) Restaura o SQLite a partir do backup, ANTES de iniciar o app.
# -if-db-not-exists: não sobrescreve banco existente; -if-replica-exists: primeiro boot sem backup é sucesso.
/usr/bin/litestream restore -if-db-not-exists -if-replica-exists \
  -o /var/lib/autochannel/data/autochannel.db \
  "s3://$BUCKET/backup/autochannel.db"
chown -R autochannel:autochannel /var/lib/autochannel

# --- 7) Serviços. O app só sobe se já estiver instalado em /opt/autochannel/venv.
# TODO(F6-T05): definir a entrega do app (wheel ou imagem) para /opt/autochannel/venv.
systemctl enable caddy litestream
if [ -x /opt/autochannel/venv/bin/autochannel ]; then
  systemctl enable autochannel
  systemctl restart autochannel
else
  echo "AVISO: app não instalado em /opt/autochannel/venv (TODO F6-T05). Serviço autochannel não iniciado."
fi
systemctl restart litestream
systemctl restart caddy

echo "bootstrap: concluído $(date -u +%Y-%m-%dT%H:%M:%SZ)"
