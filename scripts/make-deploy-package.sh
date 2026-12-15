#!/usr/bin/env bash
# Build paperhub-os-deploy.tar.gz next to the repo (or at $1).
# Source + deploy files only: no node_modules, dist, .venv, .git,
# real .env, database, or downloaded PDFs.
set -euo pipefail

repo_root="$(cd "$(dirname "$0")/.." && pwd)"
out="${1:-$repo_root/../paperhub-os-deploy.tar.gz}"
out="$(mkdir -p "$(dirname "$out")" && cd "$(dirname "$out")" && pwd)/$(basename "$out")"

cd "$repo_root/.."
tar czf "$out" \
  --exclude='paperhub-os/.git' \
  --exclude='paperhub-os/.env' \
  --exclude='paperhub-os/proxy/certs' \
  --exclude='paperhub-os/AUTH-CREDENTIALS.txt' \
  --exclude='paperhub-os/.state' \
  --exclude='paperhub-os/.github' \
  --exclude='paperhub-os/.pytest_cache' \
  --exclude='paperhub-os/backend/.venv' \
  --exclude='paperhub-os/backend/.pytest_cache' \
  --exclude='paperhub-os/backend/data' \
  --exclude='paperhub-os/data' \
  --exclude='paperhub-os/frontend/node_modules' \
  --exclude='paperhub-os/frontend/dist' \
  --exclude='*/__pycache__' \
  --exclude='*.pyc' \
  --exclude='*.db' \
  --exclude='*.db-*' \
  --exclude='*.pdf' \
  --exclude='*.tar.gz' \
  paperhub-os

echo "package: $out"
echo "size:    $(stat -c%s "$out") bytes"
echo "files:   $(tar tzf "$out" | grep -vc '/$')"
echo "sha256:  $(sha256sum "$out" | cut -d' ' -f1)"
