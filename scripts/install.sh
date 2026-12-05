#!/usr/bin/env bash
# Cài Python venv + PyTorch (CUDA 13.0) + ComfyUI (bản cố định) + thư viện của Forge.
# Dùng trong Dockerfile, và cũng chạy được trực tiếp trên VM Ubuntu 24.04 có driver NVIDIA >= 580.
set -euo pipefail

FORGE_DIR=${FORGE_DIR:-/opt/forge}
VENV=${VENV:-/opt/venv}
COMFY_DIR=${COMFY_DIR:-/opt/ComfyUI}
COMFYUI_REF=${COMFYUI_REF:-v0.47.3}
TORCH_INDEX=${TORCH_INDEX:-https://download.pytorch.org/whl/cu130}

if [ ! -x "$VENV/bin/python" ]; then
  python3 -m venv "$VENV"
fi
"$VENV/bin/pip" install --no-cache-dir --upgrade pip wheel
"$VENV/bin/pip" install --no-cache-dir torch torchvision torchaudio --index-url "$TORCH_INDEX"

if [ ! -d "$COMFY_DIR/.git" ]; then
  git clone --depth 1 --branch "$COMFYUI_REF" https://github.com/comfyanonymous/ComfyUI.git "$COMFY_DIR"
fi
"$VENV/bin/pip" install --no-cache-dir -r "$COMFY_DIR/requirements.txt"
"$VENV/bin/pip" install --no-cache-dir -r "$FORGE_DIR/requirements.txt"

"$VENV/bin/python" -c "import torch; print('torch', torch.__version__, 'cuda build', torch.version.cuda)"
echo "Install complete: ComfyUI $COMFYUI_REF at $COMFY_DIR, venv $VENV"
