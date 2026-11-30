# 小店导演 · ShopFilm AI

面向小店老板的 AI 商业短视频导演工具：**传图 + 一句话 → 选择横竖屏画幅 → 确认创意 → 审核分镜首帧 → 生成视频 → 预览 / 单镜重拍 → 导出 15–30s MP4**。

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

首次启动会自动生成：示例商品占位图（`backend/assets/demo/`）、程序合成音效与字幕用粗体字体实例（`storage/cache/`）。
背景音乐为 Kevin MacLeod（incompetech.com）的 16 首曲目，CC BY 4.0，**成片发布时需署名**（界面「模型与音乐署名」里可查看曲名和授权；新增节选的来源见 [曲目表](backend/assets/bgm/README.md)）。

## 模型配置

模型在界面右上角「模型配置」与每一步顶部的「本步使用的模型」看板里切换（存于 `storage/model_settings.json`）。**优先走火山方舟 Agent Plan**：

| 环节 | 默认 | 说明 |
|---|---|---|
| 识图 / 创意 / 分镜 / 改写 / 质检 / 发布文案 | Agent Plan · DeepSeek-V4.1-Flash | 交互步骤关闭深度思考（拆分镜从 ~100s 降到 ~20s），规则由代码兜底 |
| 首帧生图 | Agent Plan · Seedream 5.5 | 每镜 2 张候选，由视觉模型对照商品原图质检后择优 |
| 视频生成 | MiniMax · H3-Lite 480P（默认） | 按秒计费、成本低，适合反复试拍；成片可在看板切 768P。Key 写入 `MINIMAX_API_KEY`（国内账号用 `https://api.minimax.cn`） |
| 视频生成（备选） | 方舟按量 · Seedance 2.5 Flash | **按量计费**，价格较高；生成前有确认摘要。测试请用 Mock |
| 配音 | Agent Plan · 豆包语音合成 2.0 | 8 个音色（含免费 Edge 晓晓），支持语气指令与语速；整段合成后按字级时间戳切镜 |

测试时用独立存储目录避免误触计费：`SHOPFILM_STORAGE=<临时目录>`，并在该目录的 `model_settings.json` 里把 `video` 设为 `preset_mock_video`。

Mock 产物均带紫色 **MOCK** 水印，导出文件名带 `_MOCK`，**不能作为参赛成片**。

## 架构要点（对应 V1.2 修订）

- **单一渲染管线**（`services/render.py`）：预览与导出同一流程——每镜归一化 + 贴片淡入上滑 → xfade 转场（不改变镜头起点）→ ASS 逐字动态字幕（`services/subtitles.py`，卡拉 OK 填色 + 关键词弹出）；音频为配音全局时间轴 + BGM 侧链闪避 + 转场/价格卡音效 → 响度 -14 LUFS。
- **先音后画**：拆完分镜即整段配音（`providers/tts.py: synth_script`），按真实语速把每镜时长对齐到 3–5s。
- **首帧改原图**（`director._edit_keyframe_prompt`）：成品镜头的首帧是对商家照片做“编辑”（只改景别、布景、光线），不让模型凭文字重画商品；文字描述只作备注，冲突时以照片为准。
- **镜头动作库**（`services/shot_recipes.py`）：按品类（饮品 / 甜品烘焙 / 通用）提供验证过的安全镜头（微距推近、杯壁水珠、光影流动、拉远留白…），并按照片特征过滤（有冰才有水珠、热饮才有热气）。分镜只能从库里选动作，原则是“动光、动手、动镜头，商品本体不动”；高风险动作（手部、环绕、冰块）标注“较难”，全片最多 1 个。
- **AI 质检**（`services/critic.py`）：首帧 best-of-2，视觉模型逐项打分（商品一致 / 无乱码文字 / 符合分镜），不合格给出一键重绘意见。
- **视频质检**（`services/video_qc.py`）：视频生成后抽开头 / 中间 / 结尾三帧，与该镜首帧对比商品是否漂移、有无文字或畸形手、动作是否发生，并用像素差检测“画面几乎没动”。结果仅作建议，重拍需商家确认（会再计费一次）。
- **导演手记**（`services/journal.py`）：记录 AI 每一步的决定与理由，工作台实时展示，首页「看 AI 拍一支」回放。
- **商品美化与发布包**：生图模型以商品原图与已确认的商品名制作展示照，保留商品本体。分镜使用同一张美化图，发布封面从美化图按画幅重新构图。提供抖音 9:16、小红书 3:4 封面，横屏作品另有 16:9 封面。文案经事实锁与极限词过滤。
- **预览 MP4**：后端合成激活版本视频、配音和配乐。竖屏为 540×960，横屏为 960×540，正式导出的短边均为 1080 像素。前端以预览为唯一时钟，没有视频的镜头先用首帧静帧占位。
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
