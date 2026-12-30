#!/usr/bin/env bash
# One-time setup for script2video on Ubuntu 24.04 (Intel Core Ultra / Arc GPU).
#
#   ./setup.sh                  # env + OVMS only
#   ./setup.sh --convert-model  # also download + convert the video model (~25 GB, 15-40 min)
#   PRECISION=INT8 ./setup.sh --convert-model
#   HTTPS_PROXY=http://proxy:port ./setup.sh
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"
CONVERT=0
PRECISION="${PRECISION:-INT4}"
OVMS_VERSION="${OVMS_VERSION:-2026.5.1}"
for a in "$@"; do
  case "$a" in
    --convert-model) CONVERT=1 ;;
    --precision=*) PRECISION="${a#*=}" ;;
    --models-dir=*) S2V_MODELS_DIR="${a#*=}" ;;
    *) echo "Unknown arg $a"; exit 1 ;;
  esac
done
MODELS_DIR="${S2V_MODELS_DIR:-$ROOT/models}"
export S2V_MODELS_DIR="$MODELS_DIR"
mkdir -p "$MODELS_DIR"
printf '%s' "$MODELS_DIR" > "$ROOT/.models_dir"
echo "Models directory: $MODELS_DIR  (saved in .models_dir)"

# ---- System packages -------------------------------------------------------
. /etc/os-release
if [ "${ID:-}" != "ubuntu" ] || [ "${VERSION_ID:-}" != "24.04" ]; then
  echo "This setup script requires Ubuntu 24.04; found ${PRETTY_NAME:-unknown OS}." >&2
  echo "Other Linux distributions require a separately validated OVMS and Python setup." >&2
  exit 1
fi
echo "Installing Ubuntu 24.04 system packages (sudo)"
sudo apt-get update
sudo apt-get install -y python3 python3-venv python3-pip curl ca-certificates libxml2 libpython3.12 python3-jinja2

# ---- Intel GPU compute runtime check ----------------------------------------
if ! compgen -G '/dev/dri/renderD*' > /dev/null; then
  echo "WARNING: no /dev/dri/renderD* device found; check the Intel GPU driver."
fi
if ! dpkg -s intel-opencl-icd >/dev/null 2>&1; then
  cat <<'EOF'
WARNING: intel-opencl-icd is not installed. OpenVINO GPU plugin needs the Intel compute runtime.
  Follow https://dgpu-docs.intel.com/driver/client/overview.html (Arc / Core Ultra) e.g.
    sudo apt-get install -y software-properties-common
    sudo add-apt-repository -y ppa:kobuk-team/intel-graphics
    sudo apt-get update
    sudo apt-get install -y libze-intel-gpu1 libze1 intel-opencl-icd clinfo intel-gsc
    sudo usermod -aG render,video $USER   # then log out / in
EOF
fi

# ---- Python venv -----------------------------------------------------------
if [ ! -d "$ROOT/.venv" ]; then
  echo "Creating virtual environment .venv"
  python3 -m venv "$ROOT/.venv"
fi
PY="$ROOT/.venv/bin/python"
if [ ! -x "$PY" ]; then
  echo "The existing .venv is not a Linux environment. Move it aside and rerun setup." >&2
  exit 1
fi
"$PY" -m pip install --upgrade pip wheel >/dev/null
echo "Installing torch (CPU build, used only for conversion)"
"$PY" -m pip install "torch>=2.1,<2.16" --index-url https://download.pytorch.org/whl/cpu
echo "Installing requirements"
"$PY" -m pip install -r "$ROOT/requirements.txt"

"$PY" - <<'EOF'
import openvino as ov
c = ov.Core()
print("OpenVINO", ov.__version__)
print("Devices:", c.available_devices)
for d in c.available_devices:
    print(" ", d, "->", c.get_property(d, "FULL_DEVICE_NAME"))
EOF

# ---- OpenVINO Model Server (chatbot LLM) ------------------------------------
if [ ! -x "$ROOT/ovms/bin/ovms" ]; then
  PKG=ovms_ubuntu24.tar.gz
  archive="$(mktemp)"
  trap 'rm -f -- "$archive"' EXIT
  echo "Downloading OVMS $OVMS_VERSION ($PKG)"
  curl -fL "https://github.com/openvinotoolkit/model_server/releases/download/v$OVMS_VERSION/$PKG" -o "$archive"
  tar -xzf "$archive" -C "$ROOT"
  rm -f -- "$archive"
  trap - EXIT
fi
"$ROOT/ovms/bin/ovms" --version

# ---- Video model conversion -------------------------------------------------
if [ "$CONVERT" = "1" ]; then
  echo "Converting Wan2.2-TI2V-5B to OpenVINO IR ($PRECISION). Needs ~32 GB RAM and 15-40 minutes."
  "$PY" "$ROOT/convert_model.py" --precision "$PRECISION"
else
  echo
  echo "Skipped video model conversion. Run later with:  .venv/bin/python convert_model.py"
fi

chmod +x "$ROOT/start.sh"
echo
echo "Setup complete. Next: ./start.sh   (starts OVMS and the Gradio studio)"
