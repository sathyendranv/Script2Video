#!/usr/bin/env bash
# Starts the LLM server and local Gradio application:
#   - OpenVINO Model Server serving the chatbot LLM (OpenAI API on http://localhost:8000/v3)
#   - Gradio chat and video studio (http://127.0.0.1:7860)
#
#   ./start.sh
#   LLM_MODEL=OpenVINO/Qwen2.5-3B-Instruct-int4-ov ./start.sh
#   ./start.sh --no-llm      # use an already-running LLM server
#   ./start.sh --stop        # stop both
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"
LLM_MODEL="${LLM_MODEL:-OpenVINO/Qwen2.5-7B-Instruct-int4-ov}"
LLM_DEVICE="${LLM_DEVICE:-GPU}"
LLM_PORT="${LLM_PORT:-8000}"
LLM_CACHE_GB="${LLM_CACHE_GB:-2}"
VIDEO_DEVICE="${S2V_DEVICE:-GPU}"
UI_PORT="${S2V_UI_PORT:-7860}"
RUN_LLM=1; RUN_VIDEO=1
LOGS="$ROOT/logs"; mkdir -p "$LOGS"

for a in "$@"; do
  case "$a" in
    --no-llm) RUN_LLM=0 ;;
    --no-video) RUN_VIDEO=0 ;;
    --stop)
      for f in "$LOGS"/*.pid; do
        [ -f "$f" ] || continue
        pid=$(cat "$f"); kill "$pid" 2>/dev/null && echo "stopped $(basename "$f" .pid) ($pid)" || true
        rm -f "$f"
      done
      exit 0 ;;
    *) echo "Unknown arg $a"; exit 1 ;;
  esac
done

PY="$ROOT/.venv/bin/python"
[ -x "$PY" ] || { echo "Run ./setup.sh first."; exit 1; }
if [ -z "${S2V_MODELS_DIR:-}" ]; then
  if [ -f "$ROOT/.models_dir" ]; then S2V_MODELS_DIR="$(cat "$ROOT/.models_dir")"; else S2V_MODELS_DIR="$ROOT/models"; fi
fi
export S2V_MODELS_DIR
mkdir -p "$S2V_MODELS_DIR"
echo "Models directory: $S2V_MODELS_DIR"

if [ "$RUN_LLM" = "1" ]; then
  OVMS="$ROOT/ovms/bin/ovms"
  [ -x "$OVMS" ] || { echo "OVMS not found. Run ./setup.sh first."; exit 1; }
  if existing=$(curl --noproxy '*' -fsS --max-time 3 "http://127.0.0.1:$LLM_PORT/v1/config" 2>/dev/null); then
    if ! printf '%s' "$existing" | "$PY" -c 'import json,sys; sys.exit(0 if sys.argv[1] in json.load(sys.stdin) else 1)' "$LLM_MODEL"; then
      echo "OVMS is running but does not serve $LLM_MODEL." >&2; exit 1
    fi
    echo "Using existing OVMS on port $LLM_PORT."
  else
    echo "Starting OVMS: $LLM_MODEL on $LLM_DEVICE -> http://localhost:$LLM_PORT/v3"
    nohup "$OVMS" --source_model "$LLM_MODEL" --model_repository_path "$S2V_MODELS_DIR" \
        --task text_generation --target_device "$LLM_DEVICE" --cache_size "$LLM_CACHE_GB" \
        --rest_port "$LLM_PORT" --rest_bind_address 127.0.0.1 --log_level INFO > "$LOGS/ovms.log" 2>&1 &
    echo $! > "$LOGS/ovms.pid"
  fi
fi

if [ "$RUN_VIDEO" = "1" ]; then
  echo "Starting Gradio on http://127.0.0.1:$UI_PORT"
  S2V_DEVICE="$VIDEO_DEVICE" S2V_UI_PORT="$UI_PORT" S2V_LLM_MODEL="$LLM_MODEL" \
    S2V_LLM_URL="http://127.0.0.1:$LLM_PORT/v3" nohup "$PY" -m script2video.app > "$LOGS/ui.log" 2>&1 &
  echo $! > "$LOGS/ui.pid"
fi

cat <<EOF

Open http://127.0.0.1:$UI_PORT after startup.
Logs: $LOGS/ovms.log, $LOGS/ui.log      Stop: ./start.sh --stop
Check LLM readiness: curl http://localhost:$LLM_PORT/v1/config
EOF
