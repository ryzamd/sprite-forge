#!/usr/bin/env bash
# Cho VM GPU Ubuntu "trắng" (VNG Cloud, EzyCloudX...): cài Docker + NVIDIA Container Toolkit,
# rồi chạy Forge. Yêu cầu: VM đã có driver NVIDIA >= 580 (nvidia-smi chạy được).
#
#   sudo APP_PASSWORD=matkhau IMAGE=ghcr.io/<user>/vandao-sprite-forge:latest bash scripts/vm_bootstrap.sh
#   # hoặc build ngay trên VM từ mã nguồn (không cần registry):
#   sudo APP_PASSWORD=matkhau BUILD_LOCAL=1 bash scripts/vm_bootstrap.sh
set -euo pipefail

IMAGE=${IMAGE:-vandao-sprite-forge:local}
DATA=${DATA:-/data/forge}
PORT=${PORT:-7860}

if ! command -v nvidia-smi >/dev/null || ! nvidia-smi >/dev/null; then
  echo "LỖI: chưa có driver NVIDIA. Chọn image VM có sẵn driver (>= 580) rồi chạy lại." >&2
  exit 1
fi
nvidia-smi --query-gpu=name,memory.total,driver_version --format=csv

if ! command -v docker >/dev/null; then
  curl -fsSL https://get.docker.com | sh
fi

if ! dpkg -s nvidia-container-toolkit >/dev/null 2>&1; then
  curl -fsSL https://nvidia.github.io/libnvidia-container/gpgkey \
    | gpg --dearmor -o /usr/share/keyrings/nvidia-container-toolkit-keyring.gpg
  curl -fsSL https://nvidia.github.io/libnvidia-container/stable/deb/nvidia-container-toolkit.list \
    | sed 's#deb https://#deb [signed-by=/usr/share/keyrings/nvidia-container-toolkit-keyring.gpg] https://#g' \
    > /etc/apt/sources.list.d/nvidia-container-toolkit.list
  apt-get update && apt-get install -y nvidia-container-toolkit
  nvidia-ctk runtime configure --runtime=docker
  systemctl restart docker
fi

if [ "${BUILD_LOCAL:-0}" = "1" ]; then
  docker build -t "$IMAGE" "$(cd "$(dirname "$0")/.." && pwd)"
else
  docker pull "$IMAGE"
fi

mkdir -p "$DATA"
docker rm -f forge >/dev/null 2>&1 || true
docker run -d --name forge --gpus all --restart unless-stopped \
  -p "$PORT:7860" -v "$DATA:/workspace" \
  -e APP_PASSWORD="${APP_PASSWORD:-}" -e HF_ENDPOINT="${HF_ENDPOINT:-https://huggingface.co}" \
  -e HF_TOKEN="${HF_TOKEN:-}" \
  "$IMAGE"

echo "Forge đang chạy. Web UI: http://<IP-VM>:$PORT  (log: docker logs -f forge)"
echo "Lần đầu sẽ tải khoảng 60 GB model vào $DATA/models trước khi ComfyUI sẵn sàng."
