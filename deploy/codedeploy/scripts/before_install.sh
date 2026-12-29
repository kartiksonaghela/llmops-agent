#!/usr/bin/env bash
set -euo pipefail

export DEBIAN_FRONTEND=noninteractive

APP_DIR="/opt/hiring-agent"
APP_USER="ubuntu"

# Remove stale Docker repository files before updating package lists.
rm -f /etc/apt/sources.list.d/docker.sources
rm -f /etc/apt/sources.list.d/docker.list

apt-get update
apt-get install -y ca-certificates curl gnupg jq unzip

install -m 0755 -d /etc/apt/keyrings

if [ ! -f /etc/apt/keyrings/docker.gpg ]; then
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg \
    | gpg --dearmor -o /etc/apt/keyrings/docker.gpg
  chmod a+r /etc/apt/keyrings/docker.gpg
fi

. /etc/os-release
DOCKER_UBUNTU_CODENAME="${UBUNTU_CODENAME:-${VERSION_CODENAME:-}}"

if [ -z "${DOCKER_UBUNTU_CODENAME}" ]; then
  echo "Could not determine the Ubuntu codename from /etc/os-release" >&2
  exit 1
fi

printf 'deb [arch=%s signed-by=/etc/apt/keyrings/docker.gpg] https://download.docker.com/linux/ubuntu %s stable\n' \
  "$(dpkg --print-architecture)" \
  "${DOCKER_UBUNTU_CODENAME}" \
  > /etc/apt/sources.list.d/docker.list

apt-get update
apt-get install -y docker-ce docker-ce-cli containerd.io \
  docker-buildx-plugin docker-compose-plugin

systemctl enable --now docker

if ! command -v aws >/dev/null 2>&1; then
  AWSCLI_TMP="$(mktemp -d)"
  curl -fsSL https://awscli.amazonaws.com/awscli-exe-linux-x86_64.zip \
    -o "${AWSCLI_TMP}/awscliv2.zip"
  unzip -q "${AWSCLI_TMP}/awscliv2.zip" -d "${AWSCLI_TMP}"
  "${AWSCLI_TMP}/aws/install"
  rm -rf "${AWSCLI_TMP}"
fi

install -d -o "${APP_USER}" -g "${APP_USER}" -m 0755 "${APP_DIR}"
usermod -aG docker "${APP_USER}"