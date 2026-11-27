# 小店导演 · ShopFilm AI

面向小店老板的 AI 商业短视频导演工具：**传图 + 一句话 → 确认创意 → 审核分镜首帧 → 生成视频 → 预览 / 单镜重拍 → 导出 15–30s 竖屏 MP4**。

设计文档：`ShopFilm_AI_项目设计文档_V1.2.md`（含赛题内容，已在 `.gitignore` 中排除，**不要提交到公开仓库**）。

## 快速开始（Windows）

依赖：[uv](https://docs.astral.sh/uv/)、Node.js 20+。FFmpeg 由 `imageio-ffmpeg` 自动提供，无需安装。

```bat
start-dev.bat     :: 开发：后端 :8765 + 前端 :5173（打开 http://localhost:5173）
start-demo.bat    :: 演示：构建前端后由后端统一托管（打开 http://localhost:8765）
```

手动启动：

```bash
cd backend && cp .env.example .env && uv sync
.venv/Scripts/python -m uvicorn app.main:app --port 8765 --reload
cd frontend && npm install && npm run dev
```

首次启动会自动生成：示例商品占位图（`backend/assets/demo/`）和两首程序合成 BGM（`backend/assets/bgm/`）。

## Provider 配置（`backend/.env`）

| 环节 | 开关 | 当前默认 | 真实实现 |
|---|---|---|---|
| 识图 / 创意 / 分镜 / 改写 | `LLM_PROVIDER` | `mock`（模板） | 火山方舟 Doubao（OpenAI 兼容 `chat/completions`，JSON 输出 + 校验重试） |
| 首帧生图 | `IMAGE_PROVIDER` | `mock`（Pillow 合成） | 火山方舟 Seedream（参考图生图，需 4.x） |
| 视频生成 | `VIDEO_PROVIDER` | `mock`（FFmpeg 推镜） | 火山方舟 Seedance I2V（**待接入密钥**） |
| 配音 | `TTS_PROVIDER` | `edge`（仅开发兜底，失败自动静音） | 豆包 TTS `volc` |

Mock 产物均带紫色 **MOCK** 水印，导出文件名带 `_MOCK`，界面顶部会提示开发模式，**不能作为参赛成片**。

### 拿到视频模型密钥后（设计文档 §7.4）

1. `.env` 填 `ARK_API_KEY`、`ARK_VIDEO_MODEL`，设 `VIDEO_PROVIDER=ark`。
2. 核实模型能力，相应设置：
   - 支持 3/4/5 秒整数时长 → `ARK_VIDEO_INT_DURATION=true`（否则生成 5s 后由渲染管线裁剪）；
   - 支持首尾帧 → `ARK_VIDEO_SUPPORTS_LAST_FRAME=true`（过程镜头会以成品首帧收尾）。
3. 后端运行时执行 `backend/.venv/Scripts/python backend/scripts/e2e_demo.py`，产出第一支真实 20s 成片。

`app/services/providers/video.py` 中的 `ArkSeedanceVideo` 按公开 API 编写（`contents/generations/tasks`，文本命令 `--resolution/--ratio/--duration`），首次联调时请以实际接口为准。

## 架构要点（对应 V1.2 修订）

- **单一渲染源**：每镜一张 1080×1920 透明 PNG 贴片（`services/overlay.py`），预览时叠在播放器上，导出时烧录进视频，预览与导出一致。
- **预览 MP4**：后端把激活版本视频 + 配音 + BGM 拼成 540×960 单文件，前端以它为唯一时钟；没有视频的镜头先用首帧静帧占位。
- **Product Lock**：价格 / 优惠只用正则从商家原话中提取（`director.extract_price/extract_promo`）；审核清单检查文案与事实锁是否一致、是否含广告法极限词。
- **时长硬约束**：单镜 3–5s，总时长必须在 15–30s，否则禁止导出；字数上限 = ⌊4 ×（时长 − 0.5）⌋。
- **任务健壮性**：生成接口幂等；服务重启后自动恢复 `pending/running` 任务；远程结果立即落盘。
- **失效传播**：首帧、视频、配音、预览、创意方案在上游变更后都会标记“已过期”，由用户决定是否重新生成。
- **一键导演**：`POST /api/projects/{id}/autopilot`，自动走完全流程到成片预览。

## 目录

```
backend/
  app/
    main.py              FastAPI 入口（/api, /media, /builtin, 托管 frontend/dist）
    models.py            Project / ProductBrief / MediaAsset / CreativeBrief / Shot / GenerationTask / ExportJob
    routers/api.py       REST 接口（设计文档 §9）
    services/
      director.py        AI 编排 + 事实 / 合规规则
      ops.py             业务操作、审核清单、聚合状态、一键导演
      worker.py          异步任务（并发限制、幂等、启动恢复）
      render.py          FFmpeg 预览 / 导出管线
      overlay.py         Pillow 贴片
      providers/         llm / image / video / tts 适配器（mock + ark/volc）
    seed/demo_product.json   唯一示例商品数据源
  assets/                字体（Noto Sans SC, OFL）、BGM、示例图
  scripts/e2e_demo.py    命令行端到端跑通
frontend/                React + TS + Vite + Tailwind v4 + TanStack Query
```

## 提交前待办

- [ ] 用本人实拍的桂花燕麦拿铁照片替换 `backend/assets/demo/latte_1.jpg`、`latte_2.jpg`（当前为程序绘制的占位图）
- [ ] 接入真实 LLM / Seedream / Seedance / 豆包 TTS，关闭所有 mock
- [ ] 用真实 Provider 产出代表作并录屏（等待处标注“加速 ×N”）
- [ ] 诚信说明：列明模型版本、BGM（当前为程序合成）、字体许可、示例图来源
