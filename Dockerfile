# VanDao Sprite Forge: ComfyUI (Qwen-Image-Edit-2511 + Wan 2.2) + web UI.
# Model weights are NOT baked in; they download to $DATA_DIR/models on first start.
FROM ubuntu:24.04

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    NVIDIA_VISIBLE_DEVICES=all \
    NVIDIA_DRIVER_CAPABILITIES=compute,utility \
    FORGE_DIR=/opt/forge VENV=/opt/venv COMFY_DIR=/opt/ComfyUI \
    DATA_DIR=/workspace PORT=7860

RUN apt-get update && apt-get install -y --no-install-recommends \
        python3 python3-venv python3-dev build-essential git curl ca-certificates \
        libgl1 libglib2.0-0 tini \
    && rm -rf /var/lib/apt/lists/*

ARG COMFYUI_REF=v0.47.3
ARG TORCH_INDEX=https://download.pytorch.org/whl/cu130
COPY requirements.txt /opt/forge/requirements.txt
COPY scripts/install.sh /opt/forge/scripts/install.sh
RUN COMFYUI_REF=$COMFYUI_REF TORCH_INDEX=$TORCH_INDEX bash /opt/forge/scripts/install.sh

COPY . /opt/forge
RUN chmod +x /opt/forge/scripts/*.sh

EXPOSE 7860
ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["bash", "/opt/forge/scripts/start.sh"]
