#!/usr/bin/env bash
# 为 PaperHub OS 反向代理生成自签证书和 Basic Auth 凭据。
# 用法: bash scripts/setup-auth.sh [用户名] [密码]
# 不传密码时生成随机密码，并写入 AUTH-CREDENTIALS.txt（chmod 600）。
set -Eeuo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

CADDY_IMAGE="${CADDY_IMAGE:-caddy:2.11.4-alpine@sha256:5f5c8640aae01df9654968d946d8f1a56c497f1dd5c5cda4cf95ab7c14d58648}"
USER_NAME="${1:-paperhub}"
PASSWORD="${2:-}"

command -v openssl >/dev/null 2>&1 || { echo "openssl not found" >&2; exit 1; }
command -v docker >/dev/null 2>&1 || { echo "docker not found" >&2; exit 1; }

if [[ -z "$PASSWORD" ]]; then
  PASSWORD="$(python3 -c 'import secrets,string; print("".join(secrets.choice(string.ascii_letters+string.digits) for _ in range(18)))')"
fi

PUBLIC_IP="${PUBLIC_IP:-$(curl -fsS -m 8 https://ifconfig.me 2>/dev/null || true)}"
if [[ -z "$PUBLIC_IP" ]]; then
  PUBLIC_IP="$(hostname -I | awk '{print $1}')"
fi

[[ -f .env ]] || cp .env.example .env
mkdir -p proxy/certs

if [[ ! -s proxy/certs/cert.pem || ! -s proxy/certs/key.pem ]]; then
  echo "[auth] generating self-signed certificate for IP ${PUBLIC_IP} (SAN: ${PUBLIC_IP}, 127.0.0.1, localhost)"
  openssl req -x509 -newkey rsa:2048 -sha256 -days 825 -nodes \
    -subj "/CN=${PUBLIC_IP}" \
    -addext "subjectAltName=IP:${PUBLIC_IP},IP:127.0.0.1,DNS:localhost" \
    -keyout proxy/certs/key.pem -out proxy/certs/cert.pem >/dev/null 2>&1
  chmod 600 proxy/certs/key.pem
  chmod 644 proxy/certs/cert.pem
else
  echo "[auth] keeping existing certificate in proxy/certs/"
fi

echo "[auth] hashing password with Caddy bcrypt"
HASH="$(docker run --rm "$CADDY_IMAGE" caddy hash-password --plaintext "$PASSWORD" | tr -d '\r\n')"
if [[ -z "$HASH" ]]; then
  echo "[auth] failed to hash password" >&2
  exit 1
fi

python3 - "$ROOT/.env" "$USER_NAME" "$HASH" <<'PY'
import sys
from pathlib import Path
env_path = Path(sys.argv[1])
user, password_hash = sys.argv[2], sys.argv[3]
lines = env_path.read_text().splitlines()
seen = set()
out = []
for line in lines:
    if line.startswith("BASIC_AUTH_USER="):
        out.append(f"BASIC_AUTH_USER={user}"); seen.add("user")
    elif line.startswith("BASIC_AUTH_HASH="):
        out.append(f"BASIC_AUTH_HASH='{password_hash}'"); seen.add("hash")
    else:
        out.append(line)
if "user" not in seen:
    out.append(f"BASIC_AUTH_USER={user}")
if "hash" not in seen:
    out.append(f"BASIC_AUTH_HASH='{password_hash}'")
env_path.write_text("\n".join(out) + "\n")
PY

PORT="$(grep -E '^APP_PORT=' .env | tail -1 | cut -d= -f2)"
PORT="${PORT:-18475}"
cat > "$ROOT/AUTH-CREDENTIALS.txt" <<CRED
username=${USER_NAME}
password=${PASSWORD}
url=https://${PUBLIC_IP}:${PORT}/
generated_at=$(date -u +%Y-%m-%dT%H:%M:%SZ)
CRED
chmod 600 "$ROOT/AUTH-CREDENTIALS.txt"

echo
echo "HTTPS + Basic Auth 已写入 .env / proxy/certs/"
echo "  用户名: ${USER_NAME}"
echo "  密码  : ${PASSWORD}"
echo "  地址  : https://${PUBLIC_IP}:${PORT}/"
echo "  凭据文件: ${ROOT}/AUTH-CREDENTIALS.txt (600)"
echo "后续步骤: docker compose up -d"
