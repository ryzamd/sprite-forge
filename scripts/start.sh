#!/usr/bin/env bash
# Entry point: web UI lên ngay; song song đó tải model (nếu thiếu) rồi khởi động ComfyUI.
set -euo pipefail

export FORGE_DIR=${FORGE_DIR:-/opt/forge}
export VENV=${VENV:-/opt/venv}
export COMFY_DIR=${COMFY_DIR:-/opt/ComfyUI}
export DATA_DIR=${DATA_DIR:-/workspace}
export MODELS_DIR=${MODELS_DIR:-$DATA_DIR/models}
export PORT=${PORT:-7860}
LOGS=$DATA_DIR/logs
mkdir -p "$MODELS_DIR"/{diffusion_models,text_encoders,vae,loras} "$DATA_DIR/projects" "$LOGS"

if [ -z "${APP_PASSWORD:-}" ]; then
  if [ ! -f "$DATA_DIR/.app_password" ]; then
    "$VENV/bin/python" -c "import secrets; print(secrets.token_urlsafe(12))" > "$DATA_DIR/.app_password"
  fi
  APP_PASSWORD=$(cat "$DATA_DIR/.app_password")
  export APP_PASSWORD
  echo "============================================================"
  echo " APP_PASSWORD chưa đặt. Mật khẩu web UI: $APP_PASSWORD"
  echo " (lưu tại $DATA_DIR/.app_password)"
  echo "============================================================"
fi

cat > /tmp/extra_model_paths.yaml <<EOF
forge:
  base_path: $MODELS_DIR
  diffusion_models: diffusion_models
  text_encoders: text_encoders
  vae: vae
  loras: loras
EOF

(
  cd "$FORGE_DIR"
  if [ "${SKIP_MODEL_DOWNLOAD:-0}" != "1" ]; then
    "$VENV/bin/python" -m forge.cli download-models 2>&1 | tee -a "$LOGS/models.log"
  fi
  echo "Starting ComfyUI..."
  exec "$VENV/bin/python" "$COMFY_DIR/main.py" --listen 127.0.0.1 --port 8188 \
    --extra-model-paths-config /tmp/extra_model_paths.yaml \
    --input-directory /tmp/comfy/input --output-directory /tmp/comfy/output \
    ${COMFY_ARGS:-} >> "$LOGS/comfy.log" 2>&1
) &

cd "$FORGE_DIR"
exec "$VENV/bin/uvicorn" forge.app:app --host 0.0.0.0 --port "$PORT"
