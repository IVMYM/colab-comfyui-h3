# colab-comfyui-h3

在 Google Colab 上通过 **ComfyUI** 与 **MiniMax H3**（图生视频 / image-to-video）远程出片的脚本与参考工作流。笔记本端用 [google-colab-cli](https://github.com/googlecolab/colab-cli) 开 VM、跑 setup，并在本机轮询长任务状态；短片验证通过后再跑长片。

---

## 前置条件

| 项目 | 说明 |
|------|------|
| **colab-cli** | 已安装并完成登录；每个项目使用**独立 session 名称**和**独立 `--config` JSON**（勿与别的 Colab 作业混用）。 |
| **Colab 账号** | 需要 **Colab 付费 / 会员**（Compute Units）。默认 GPU：**L4**。 |
| **本仓库** | 克隆到本机；首帧图放在本机，**不要提交到 Git**（见 `.gitignore`）。 |
| **磁盘** | VM 上模型合计约 40GB+，首次 `02_download_models.sh` 需较长时间。 |

### 创建独立 Colab 配置（示例）

```bash
# 地铁 15s 场景（示例 session 名）
colab config create --name comfy-h3-metro --write-config ~/.config/colab-cli/comfy-h3-metro.json

# 舞蹈 20s 场景（另一套 session，避免串线）
colab config create --name comfy-h3-dance --write-config ~/.config/colab-cli/comfy-h3-dance.json

export COLAB_CLI_CONFIG="$HOME/.config/colab-cli/comfy-h3-metro.json"
```

本仓库的 `scripts/colab.sh` 会读取 `COLAB_CLI_CONFIG`（默认 `~/.config/colab-cli/comfy-h3.json`），并固定 `COLAB_CLI_ASSIGN_RETRIES=0`。

---

## 目录结构

```
scripts/
  01_setup_comfyui.sh      # VM 内：装依赖、克隆 ComfyUI、装 PyTorch/cu130（可回退）
  02_download_models.sh    # VM 内：aria2 拉取 MiniMax H3 权重到正确文件名
  03_start_comfyui.sh      # VM 内：后台启动 ComfyUI :8188
  04_queue_generate.py     # VM 内：上传首帧、组 API prompt、排队并轮询写 status JSON
  colab.sh                   # 本机：带独立 config 调用 colab 子命令
prompts/                     # 示例提示词（地铁 15s、舞蹈 20s、ethereal 变体）
workflows/                   # 导出的 API JSON 与 workflow_notes（分辨率/帧数备忘）
video_minimax_h3_i2v.official.json   # Comfy 官方 MiniMax H3 I2V 工作流（参考）
```

---

## 标准流程

### 0. 开工前（本机）

```bash
colab usage                    # 确认还有 Compute Units；**不要**用 CLI 购买算力
export COLAB_CLI_ASSIGN_RETRIES=0
export COLAB_CLI_CONFIG="$HOME/.config/colab-cli/comfy-h3-metro.json"
```

### 1. 申请 GPU 并启动 session

- 只申请 **T4 或 L4**（生产默认 **L4**）。**不要**自动接受 A100 / G4 / H100 等升级。
- 若分配返回 **503**，保持 GPU 类型不变，**周期性重试 L4**（配合 `COLAB_CLI_ASSIGN_RETRIES=0`），而不是换更贵的卡。

```bash
./scripts/colab.sh assign --gpu L4
./scripts/colab.sh create
```

### 2. 在 VM 上安装与下载（建议 timeout 900）

```bash
./scripts/colab.sh exec --timeout 900 -- bash -s < scripts/01_setup_comfyui.sh
./scripts/colab.sh exec --timeout 900 -- bash -s < scripts/02_download_models.sh
./scripts/colab.sh exec --timeout 900 -- bash -s < scripts/03_start_comfyui.sh
```

日志在 VM：`/content/logs/setup.log`、`download.log`、`comfyui.log`。

### 3. 永远先跑 **2 秒测试**，再跑长片

| 场景 | 测试 prompt | 测试分辨率（见 notes） | 长片 prompt | 时长 |
|------|-------------|------------------------|-------------|------|
| 地铁 | `prompts/test_2s.txt` | 736×1280（OOM 则 544×960） | `prompts/final_15s.txt` | 15s |
| 舞蹈 | `prompts/dance_test_2s.txt` | 768×1120 | `prompts/dance_final_20s.txt` | 20s |
| Ethereal 舞蹈 | `prompts/dance_ethereal_2s.txt` | 同上 | `prompts/dance_ethereal_20s.txt` + `dance_ethereal_seed.txt` | 20s |

帧数由 `04_queue_generate.py` 按 24fps 与官方 **17k+5** 网格对齐（见 `workflows/*_notes.json`）。

### 4. 排队生成（VM 后台 + 本机轮询）

将脚本与首帧传到 VM（路径自定），在 **VM 上**后台启动生成（长任务会跑在 VM 上）：

```bash
# 示例：2s 测试（metro）
./scripts/colab.sh exec --timeout 900 -- python3 /content/work/04_queue_generate.py \
  --image /content/ComfyUI/input/first_frame.jpg \
  --prompt-file /content/work/prompts/test_2s.txt \
  --width 736 --height 1280 \
  --duration 2 \
  --seed 123456789 \
  --prefix metro_test_2s \
  --status /content/work/status_metro_test.json
```

**本机**每 **60–90 秒**拉一次 status（勿对仍在运行的 prompt **重复排队**）：

```bash
./scripts/colab.sh exec --timeout 120 -- cat /content/work/status_metro_test.json
```

成片默认在 VM：`/content/ComfyUI/output/video/`（`filename_prefix` 与 `--prefix` 对应）。可用 `colab rsync` 或 `exec` 拷回本机 `outputs/`（该目录已被 gitignore）。

长片示例仅改 `--duration`、`--prompt-file`、`--prefix`、以及 `workflows/metro_final_15s_api.json` / `dance_*` 中记录的分辨率与 seed。

### 5. 成功后何时关 session

- **长片完整跑通后**，可保持 session **继续挂着**，直到你决定关机；**只关闭这一条 session**，勿误关其他 Colab 作业。

---

## 生产规则（已验证）

1. **`colab usage`**：开工前看余额；**禁止**通过 CLI 购买 Compute Units。
2. **GPU**：仅 T4/L4；503 时坚持 L4 重试，不自动上 A100 等。
3. **`COLAB_CLI_ASSIGN_RETRIES=0`**；长时间命令用 `colab exec --timeout 900`（或按需加大）。
4. **长任务在 VM 跑**；本机只轮询 status，**不要**对同一 prompt_id 重复提交。
5. **ffprobe**：Mac 本机可能缺 `libx265`，用 **VM 上** `ffprobe` 检查输出视频。
6. **对外发布**：MiniMax H3 社区许可要求，公开成片须带醒目的 **「AI 生成」/ AI generated** 标识。

---

## 官方文档与模型

- [ComfyUI MiniMax H3 教程](https://docs.comfy.org/tutorials/video/minimax/minimax-h3)
- 模型集：[Hugging Face — Comfy-Org/MiniMax-H3](https://huggingface.co/Comfy-Org/MiniMax-H3)
- 本仓库根目录的 `video_minimax_h3_i2v.official.json` 与 `workflows/*.json` 便于对照 GUI/API 节点。

---

## English (short)

Scripts and prompts to run **MiniMax H3 image-to-video** on a **Colab L4** VM with **ComfyUI**: setup → download HF weights → start API server → queue via `04_queue_generate.py`. Use a **dedicated colab-cli config per project**, run a **2s test** before any long clip, poll status from your laptop every 60–90s without re-queuing, and label public outputs as **AI generated** per the community license.

---

## License / 免责声明

示例 prompt 描述虚构或插画角色，**不包含**首帧图片。模型与 ComfyUI 遵循各自上游许可；使用者自行承担算力与内容合规责任。