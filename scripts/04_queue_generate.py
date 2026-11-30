#!/usr/bin/env python3
"""Queue a MiniMax H3 I2V job on a local ComfyUI server and poll until done.

This script is designed to be launched in the background on the Colab VM.
It writes status JSON to a status file so the Mac can poll without holding
an interactive colab exec connection.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
import traceback
import urllib.error
import urllib.request
from pathlib import Path

import requests

COMFY = os.environ.get("COMFY_URL", "http://127.0.0.1:8188")


def length_from_duration(seconds: float) -> int:
    """Snap duration in seconds to the official 17k+5 frame grid at 24 fps."""
    raw = max(5, round(seconds * 24))
    return raw + (5 - (raw % 17)) % 17


def build_prompt(
    *,
    image_name: str,
    text: str,
    width: int,
    height: int,
    duration: float,
    seed: int,
    prefix: str,
    turbo: bool = True,
    steps: int = 8,
) -> dict:
    length = length_from_duration(duration)
    unet = "minimax_h3_fl2va_pruned_int8_convrot.safetensors"
    clip = "qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors"
    video_vae = "minimax_h3_video_vae_int8_convrot.safetensors"
    audio_vae = "minimax_h3_audio_vae_fp32.safetensors"
    lora = "minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors"

    # When turbo is on, use LoRA-wrapped model and `steps` (default 8).
    # When off, use the bare UNET and 20 steps, matching the official subgraph.
    model_src = ["20", 0] if turbo else ["10", 0]
    step_count = steps if turbo else 20

    prompt = {
        "1": {
            "class_type": "LoadImage",
            "inputs": {"image": image_name},
        },
        "10": {
            "class_type": "UNETLoader",
            "inputs": {"unet_name": unet, "weight_dtype": "default"},
        },
        "11": {
            "class_type": "CLIPLoader",
            "inputs": {"clip_name": clip, "type": "minimax", "device": "default"},
        },
        "12": {
            "class_type": "VAELoader",
            "inputs": {"vae_name": video_vae},
        },
        "13": {
            "class_type": "VAELoader",
            "inputs": {"vae_name": audio_vae},
        },
        "20": {
            "class_type": "LoraLoaderModelOnly",
            "inputs": {
                "model": ["10", 0],
                "lora_name": lora,
                "strength_model": 1.0,
            },
        },
        "30": {
            "class_type": "MiniMaxH3ImageToVideo",
            "inputs": {
                "clip": ["11", 0],
                "vae": ["12", 0],
                "first_frame": ["1", 0],
                "prompt": text,
                "width": width,
                "height": height,
                "length": length,
            },
        },
        "31": {
            "class_type": "RandomNoise",
            "inputs": {"noise_seed": seed},
        },
        "32": {
            "class_type": "BasicGuider",
            "inputs": {"model": model_src, "conditioning": ["30", 0]},
        },
        "33": {
            "class_type": "KSamplerSelect",
            "inputs": {"sampler_name": "res_multistep"},
        },
        "34": {
            "class_type": "BasicScheduler",
            "inputs": {
                "model": model_src,
                "scheduler": "simple",
                "steps": step_count,
                "denoise": 1.0,
            },
        },
        "35": {
            "class_type": "SamplerCustomAdvanced",
            "inputs": {
                "noise": ["31", 0],
                "guider": ["32", 0],
                "sampler": ["33", 0],
                "sigmas": ["34", 0],
                "latent_image": ["30", 1],
            },
        },
        "40": {
            "class_type": "VAEDecode",
            "inputs": {"samples": ["35", 0], "vae": ["12", 0]},
        },
        "41": {
            "class_type": "VAEDecodeAudio",
            "inputs": {"samples": ["35", 0], "vae": ["13", 0]},
        },
        "50": {
            "class_type": "CreateVideo",
            "inputs": {
                "images": ["40", 0],
                "audio": ["41", 0],
                "fps": 24,
                "bit_depth": 8,
            },
        },
        "60": {
            "class_type": "SaveVideo",
            "inputs": {
                "video": ["50", 0],
                "filename_prefix": prefix,
                "format": "auto",
                "codec": "auto",
            },
        },
    }
    return prompt, length


def write_status(path: Path, **kw):
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"updated": time.time(), **kw}
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def upload_image(path: Path, name: str) -> str:
    with path.open("rb") as f:
        r = requests.post(
            f"{COMFY}/upload/image",
            files={"image": (name, f, "image/jpeg")},
            data={"overwrite": "true", "type": "input"},
            timeout=120,
        )
    r.raise_for_status()
    data = r.json()
    print("upload", data, flush=True)
    return data.get("name") or name


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--image", required=True)
    ap.add_argument("--prompt-file", required=True)
    ap.add_argument("--width", type=int, required=True)
    ap.add_argument("--height", type=int, required=True)
    ap.add_argument("--duration", type=float, required=True)
    ap.add_argument("--seed", type=int, default=123456789)
    ap.add_argument("--prefix", required=True)
    ap.add_argument("--status", required=True)
    ap.add_argument("--workflow-out", default="")
    ap.add_argument("--image-name", default="first_frame.jpg")
    args = ap.parse_args()

    status_path = Path(args.status)
    write_status(status_path, state="starting", args=vars(args))

    try:
        text = Path(args.prompt_file).read_text(encoding="utf-8").strip()
        image_name = upload_image(Path(args.image), args.image_name)
        prompt, length = build_prompt(
            image_name=image_name,
            text=text,
            width=args.width,
            height=args.height,
            duration=args.duration,
            seed=args.seed,
            prefix=args.prefix,
        )
        payload = {
            "prompt": prompt,
            "client_id": os.environ.get("COMFY_CLIENT_ID", "colab-comfy-h3"),
        }
        if args.workflow_out:
            Path(args.workflow_out).write_text(
                json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8"
            )

        write_status(
            status_path,
            state="queued",
            width=args.width,
            height=args.height,
            duration=args.duration,
            length=length,
            seed=args.seed,
            prefix=args.prefix,
        )

        r = requests.post(f"{COMFY}/prompt", json=payload, timeout=60)
        if r.status_code != 200:
            write_status(
                status_path,
                state="queue_error",
                http=r.status_code,
                body=r.text[:4000],
            )
            print("QUEUE ERROR", r.status_code, r.text, flush=True)
            return 2
        data = r.json()
        prompt_id = data.get("prompt_id")
        print("queued", data, flush=True)
        write_status(status_path, state="running", prompt_id=prompt_id, length=length)

        t0 = time.time()
        last_print = 0
        while True:
            time.sleep(5)
            # queue snapshot
            try:
                q = requests.get(f"{COMFY}/queue", timeout=30).json()
            except Exception as e:
                q = {"error": str(e)}
            # history
            try:
                hist = requests.get(f"{COMFY}/history/{prompt_id}", timeout=30).json()
            except Exception as e:
                hist = {}
                err = str(e)
            else:
                err = None

            elapsed = time.time() - t0
            running = q.get("queue_running") if isinstance(q, dict) else None
            pending = q.get("queue_pending") if isinstance(q, dict) else None
            n_run = len(running) if isinstance(running, list) else None
            n_pend = len(pending) if isinstance(pending, list) else None

            if hist and prompt_id in hist:
                item = hist[prompt_id]
                status = (item.get("status") or {})
                completed = status.get("completed")
                status_str = status.get("status_str")
                outputs = item.get("outputs") or {}
                files = []
                for node_id, out in outputs.items():
                    for key in ("videos", "gifs", "images", "audio"):
                        for ent in out.get(key, []) if isinstance(out, dict) else []:
                            files.append(
                                {
                                    "node": node_id,
                                    "kind": key,
                                    "filename": ent.get("filename"),
                                    "subfolder": ent.get("subfolder"),
                                    "type": ent.get("type"),
                                }
                            )
                if completed or status_str in ("success", "error"):
                    state = "success" if (completed and status_str != "error") else "error"
                    write_status(
                        status_path,
                        state=state,
                        prompt_id=prompt_id,
                        elapsed=elapsed,
                        length=length,
                        status=status,
                        files=files,
                        messages=status.get("messages"),
                    )
                    print("DONE", state, files, flush=True)
                    return 0 if state == "success" else 3

            if elapsed - last_print >= 30:
                print(
                    f"poll elapsed={elapsed:.0f}s running={n_run} pending={n_pend}",
                    flush=True,
                )
                last_print = elapsed
            write_status(
                status_path,
                state="running",
                prompt_id=prompt_id,
                elapsed=elapsed,
                length=length,
                queue_running=n_run,
                queue_pending=n_pend,
            )

            if elapsed > 4 * 60 * 60:
                write_status(status_path, state="timeout", elapsed=elapsed, prompt_id=prompt_id)
                print("TIMEOUT", flush=True)
                return 4
    except Exception:
        tb = traceback.format_exc()
        print(tb, flush=True)
        write_status(status_path, state="exception", error=tb[-4000:])
        return 1


if __name__ == "__main__":
    sys.exit(main())
