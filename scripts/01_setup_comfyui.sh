#!/usr/bin/env bash
# Remote setup for ComfyUI + MiniMax H3 on a Colab L4 VM.
# Idempotent. Logs to /content/logs/setup.log
set -euo pipefail
mkdir -p /content/logs /content/bin
exec > >(tee -a /content/logs/setup.log) 2>&1
echo "========== SETUP START $(date -Is) =========="
echo "hostname=$(hostname)"
nvidia-smi || true
echo "----- disk -----"
df -h /content /usr / 2>/dev/null || df -h
echo "----- cuda / python -----"
nvcc --version 2>/dev/null || true
python3 -V
python3 -c "import torch; print('preinstalled torch', getattr(torch,'__version__',None), 'cuda', torch.version.cuda if hasattr(torch,'version') else None, 'avail', torch.cuda.is_available())" 2>/dev/null || echo "no preinstalled torch"

export DEBIAN_FRONTEND=noninteractive
apt-get update -y
apt-get install -y --no-install-recommends aria2 git ffmpeg wget ca-certificates build-essential pkg-config

# ComfyUI (the input/ dir may already exist from an early upload)
if [ ! -d /content/ComfyUI/.git ]; then
  if [ -d /content/ComfyUI ]; then
    mkdir -p /tmp/comfy-preserve
    if [ -d /content/ComfyUI/input ]; then
      mv /content/ComfyUI/input /tmp/comfy-preserve/input
    fi
    rm -rf /content/ComfyUI
  fi
  git clone --depth 1 https://github.com/comfyanonymous/ComfyUI /content/ComfyUI
  if [ -d /tmp/comfy-preserve/input ]; then
    mkdir -p /content/ComfyUI/input
    cp -a /tmp/comfy-preserve/input/. /content/ComfyUI/input/
  fi
else
  git -C /content/ComfyUI fetch --depth 1 origin && git -C /content/ComfyUI reset --hard origin/HEAD || true
fi
git -C /content/ComfyUI log -1 --oneline
git -C /content/ComfyUI rev-parse HEAD

# Torch: prefer CUDA 13 / cu130 so int8_convrot works. Fall back to whatever
# ComfyUI requirements install if a cu130 wheel is unavailable.
echo "----- installing torch / comfy requirements -----"
python3 -m pip install -U pip wheel setuptools
# Detect driver CUDA
DRIVER_CUDA=$(nvidia-smi | sed -n 's/.*CUDA Version: \([0-9.]*\).*/\1/p' | head -1)
echo "DRIVER_CUDA=${DRIVER_CUDA}"

install_cu130() {
  python3 -m pip install -U torch torchvision torchaudio --index-url https://download.pytorch.org/whl/cu130
}

# Try cu130 first (needed for int8_convrot). Driver 12.x may still run CUDA 13
# userspace if the driver is new enough; if pip cannot find wheels, we continue
# with default and let the 2s test reveal any runtime issue.
if install_cu130; then
  echo "Installed torch from cu130 index"
else
  echo "WARNING: cu130 torch install failed; will use ComfyUI requirements torch"
fi

python3 -m pip install -r /content/ComfyUI/requirements.txt
# Helpful extras used by SaveVideo / HTTP
python3 -m pip install -U pyyaml aiohttp requests websocket-client

python3 - <<'PY'
import torch, sys
print("torch", torch.__version__)
print("cuda runtime", torch.version.cuda)
print("cuda available", torch.cuda.is_available())
if torch.cuda.is_available():
    print("device", torch.cuda.get_device_name(0))
    print("capability", torch.cuda.get_device_capability(0))
    print("vram_gb", round(torch.cuda.get_device_properties(0).total_memory/1024**3, 2))
PY

# Model dirs
mkdir -p /content/ComfyUI/models/{diffusion_models,text_encoders,vae,loras,embeddings,checkpoints,clip,clip_vision}
mkdir -p /content/ComfyUI/input /content/ComfyUI/output/video /content/work

echo "========== SETUP DEPS DONE $(date -Is) =========="
