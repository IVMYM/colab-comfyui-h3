#!/usr/bin/env bash
# Start ComfyUI API server in the background if it is not already up.
set -euo pipefail
mkdir -p /content/logs
cd /content/ComfyUI

if curl -sf http://127.0.0.1:8188/system_stats >/dev/null 2>&1; then
  echo "ComfyUI already running on :8188"
  curl -s http://127.0.0.1:8188/system_stats | python3 -m json.tool | head -80
  exit 0
fi

# Drop a stale pid
if [ -f /content/logs/comfy.pid ]; then
  old=$(cat /content/logs/comfy.pid || true)
  if [ -n "${old}" ] && kill -0 "$old" 2>/dev/null; then
    echo "Process $old exists but port 8188 is down; leaving it"
  fi
fi

export PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
export PYTHONUNBUFFERED=1
nohup python3 main.py --listen 0.0.0.0 --port 8188 --disable-auto-launch \
  > /content/logs/comfyui.log 2>&1 &
echo $! > /content/logs/comfy.pid
echo "Started ComfyUI pid=$(cat /content/logs/comfy.pid)"

for i in $(seq 1 90); do
  if curl -sf http://127.0.0.1:8188/system_stats >/dev/null 2>&1; then
    echo "ComfyUI is up after ${i}s"
    curl -s http://127.0.0.1:8188/system_stats | python3 -m json.tool | head -80
    exit 0
  fi
  sleep 2
done
echo "ERROR: ComfyUI did not become ready in 180s"
tail -n 80 /content/logs/comfyui.log || true
exit 1
