#!/usr/bin/env bash
# Download MiniMax H3 weights with aria2, forcing the official filenames (-o).
set -euo pipefail
mkdir -p /content/logs
exec > >(tee -a /content/logs/download.log) 2>&1
echo "========== DOWNLOAD START $(date -Is) =========="

BASE="https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/main"
ROOT=/content/ComfyUI/models

download_one() {
  local subdir="$1" name="$2"
  local dest="${ROOT}/${subdir}/${name}"
  if [ -f "$dest" ]; then
    local sz
    sz=$(stat -c%s "$dest" 2>/dev/null || echo 0)
    if [ "$sz" -gt 1000000 ]; then
      echo "SKIP existing $dest ($sz bytes)"
      return 0
    fi
  fi
  echo "DOWNLOAD $subdir/$name"
  aria2c -x 16 -s 16 -k 1M -c --file-allocation=none \
    --retry-wait=5 --max-tries=0 --timeout=60 \
    --auto-file-renaming=false --allow-overwrite=true \
    -d "${ROOT}/${subdir}" -o "${name}" \
    "${BASE}/${subdir}/${name}"
  ls -lh "${ROOT}/${subdir}/${name}"
}

download_one diffusion_models minimax_h3_fl2va_pruned_int8_convrot.safetensors
download_one text_encoders qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors
download_one vae minimax_h3_video_vae_int8_convrot.safetensors
download_one vae minimax_h3_audio_vae_fp32.safetensors
download_one loras minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors

echo "----- checksums / sizes -----"
python3 - <<'PY'
from pathlib import Path
expected = {
    "diffusion_models/minimax_h3_fl2va_pruned_int8_convrot.safetensors": 20970379616,
    "text_encoders/qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors": 15687142551,
    "vae/minimax_h3_video_vae_int8_convrot.safetensors": 2811065184,
    "vae/minimax_h3_audio_vae_fp32.safetensors": 605254808,
    "loras/minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors": 1956193000,
}
root = Path("/content/ComfyUI/models")
ok = True
for rel, exp in expected.items():
    p = root / rel
    if not p.exists():
        print(f"MISSING {rel}")
        ok = False
        continue
    sz = p.stat().st_size
    status = "OK" if sz == exp else f"SIZE_MISMATCH got={sz} expected={exp}"
    if sz != exp:
        ok = False
    print(f"{status} {rel} {sz}")
print("ALL_OK" if ok else "DOWNLOAD_PROBLEMS")
raise SystemExit(0 if ok else 1)
PY

echo "========== DOWNLOAD DONE $(date -Is) =========="
