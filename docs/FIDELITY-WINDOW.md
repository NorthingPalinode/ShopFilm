# 逐帧保真曲线 + 保真窗口（Fidelity Window）

> 状态：2026-11-30 立项，按阶段 0 → 3 实施。本文是实现与验收的唯一依据。

## 0. 目标与边界

视频模型一次生成里，商品常常只在**某一段时间**走样（开头起步抖动、结尾一秒变形）。本功能逐帧测量商品一致性，画出保真曲线，再从同一次生成里截取最保真的一段用于成片，**不重拍**。

- 能解决：时间上局部的商品漂移、闪帧。
- 不能解决：整段画错商品、动作没发生。这类仍判"建议重拍"，但要指出第几秒、什么问题。

### 现状数据（2026-11-30，本地库只读统计）

真实视频 49 段（MiniMax H3-Lite 41、Seedance 2.5 Flash 8），做过视频质检的 41 段里 32 段判"建议重拍"（78%）：

| 原因 | 段数 |
|---|---|
| 三项分数都合格，只因 `fix_for_prompt` 非空 | 19 |
| 动作完成度 < 5 | 9 |
| 商品一致性 < 7 | 7 |
| 静止 | 1 |

`video_qc.check_video` 的 `passed` 包含 `not fix_for_prompt`，导致提示失去意义。本功能同时**重新校准判定**（第 6 节）。

## 1. 测量与选择分离

| | 测量：保真曲线 | 选择：保真窗口 |
|---|---|---|
| 内容 | 逐帧商品一致性 + 整体瑕疵 / 动作分 | 在曲线上找时长够用、最稳的一段 |
| 成本 | 一次视觉模型调用（每段视频一次） | 纯函数，不调模型 |
| 存储 | `GenerationTask.params["fidelity"]` | 不存，`build_segments` 时按当前镜头时长实时计算 |

改口播 / 时长后只重算窗口，不重新测量。

## 2. 测量（`services/video_qc.py`）

- 采样：每 0.4 s 一帧（`FIDELITY_STEP = 0.4`），覆盖整段视频；帧缩放后拼成 3×3 九宫格（竖屏每格 360×640 → 1080×1920；横屏每格 640×360 → 1920×1080），每格左上角画编号与时间，如 `#5 · 2.0s`。超过 9 帧拆成多张。
- 一次调用：图0 = 该镜首帧（`input_keyframe_asset_id`），之后是九宫格。不再单独调用旧的 3 帧质检。
- 输出 schema（Pydantic）：

```json
{
  "frames": [{"index": 5, "product": "same|slight|changed|absent", "defect": "", "where": ""}],
  "artifacts": 9,
  "action_match": 7,
  "summary_zh": "",
  "fix_for_prompt": ""
}
```

  `defect` 取值：`变形 | 颜色层次 | 部件增减 | 文字 | 畸形手 | 闪烁 | ""`。
- 映射：`same=10, slight=7, changed=3, absent=None`（出画不计分）。`ref_mode == "none"` 的过程镜头商品分一律 10。
- 平滑：对非 None 分数做 3 点中值滤波；保留原始值供展示。
- 本地像素信号：按 10 fps 计算相邻帧差（沿用 `render.clip_motion` 的灰度缩略做法），得到 `motion[t]`；同时标记帧差突变（> 中位数 × 4 且 > 12）为 `glitch`。
- 提示词沿用现有 `check_video` 的豁免规则：运镜导致的大小 / 视差 / 构图变化不算商品问题；480P 模糊不算；裁切镜头只看入画部位；落水开场镜头的飞溅属于预期动作。

存储结构：

```json
"fidelity": {
  "version": 1,
  "step": 0.4,
  "duration": 6.03,
  "samples": [{"t": 0.0, "raw": 10, "score": 10, "product": "same", "defect": "", "where": ""}],
  "motion": [[0.0, 1.2], [0.1, 1.4]],
  "glitches": [3.7],
  "artifacts": 9,
  "action_match": 7,
  "summary": "",
  "suggestion": ""
}
```

`params["qc"]` 继续写入（由 fidelity 派生，字段兼容旧前端），`passed` 按第 6 节新规则。

## 3. 选择（新文件 `services/fidelity_window.py`，纯函数）

```
need = shot_duration + (XFADE if 下一镜有转场 else 0)
for slow in (1.00, 1.05, 1.10, 1.15):
    span = need / slow
    for a in 0.0, 0.1, …, clip_len - span:
        违反约束 → 跳过
        fmin   = 区间内平滑分数的最小值（忽略 None；区间内若全为 None 视作 10）
        motion = 区间运动能量 / 默认窗口 [0, need] 的运动能量
        glitch = 区间内是否含 glitch
排序键：(fmin ≥ 7 且无 glitch, -slow, fmin, motion ≥ 0.7, -a)，取最大
```

约束：

| 情况 | 约束 |
|---|---|
| `recipe.id in DRINK_HOOKS` | a ≤ 0.2 |
| 其他 `recipe.hook` | a ≤ 0.5 |
| 该任务 `params.last_frame_asset_id` 非空 | 窗口贴尾：a = clip_len − span |
| 有手动覆盖 `params.window_override = {"start": x}` | 用覆盖值（裁到合法范围），slow = 1 |
| 无 fidelity 数据（旧视频、Mock、测量失败） | a = 0, slow = slow_factor 现值，行为与现在完全一致 |

返回 `Window(start, slow, span, fmin, motion_ratio, ok, reason_zh, best_frame_t)`。`best_frame_t` = 窗口内分数最高且最靠近中段的采样时间，供门店卡取帧。`reason_zh` 示例：`已避开第 3.8 秒后的杯型变化，使用 0.3–4.1 秒，未重拍`；失败示例：`1.6–2.4 秒杯身变形，任何一段都避不开，建议重拍`。

## 4. 生成端

`ops.enqueue_video`：`ref_mode == "product"` 的镜头请求 `ceil(need) + 1` 秒（`FIDELITY_MARGIN = 1`）；其余不变。若 provider 只有 5/10 档（Ark 旧款非整数时长）且加 1 秒会跳档，则不加。`params["fidelity_margin"]` 记录实际加了多少。

## 5. 渲染端

| 位置 | 改动 |
|---|---|
| `render.Segment` | 新增 `source_offset: float = 0.0` |
| `_norm_segment` | 视频源加 `trim=start={offset},setpts=PTS-STARTPTS`（在 slow 之前），缓存键加入 offset |
| `clip_motion` | 增加 offset 参数 |
| `_native_audio` | `atrim=start={offset}:duration=…`，缓存键加入 offset |
| `shop.product_frame` | 增加 `at` 参数，取 `best_frame_t` 那一帧 |
| `worker.build_segments` | 调用窗口函数填 `source_offset` / `slow_factor`（`pour_layer` 的 1.22 慢放保持，窗口 slow 只在无既有慢放时生效） |
| `video_too_short` | 改为"窗口可放下"：`clip_len ≥ need / 1.15` |
| `ops.render_signature` | 加入每镜 `(start, slow)`；`RENDER_VERSION` +1 |

配音、字幕、BGM 在全片时间轴，不受影响。

## 6. 判定校准

```
passed = window.ok and artifacts ≥ 6 and action_match ≥ 5 and not static
```

`fix_for_prompt` 不再导致失败，改为"可选改进建议"。审核清单 `appearance` 项与成片页使用新结果。

## 7. 界面

- 新组件 `FidelityCurve`：第 4 步与第 5 步镜头卡片下方。横轴秒、纵轴分；绿色带 = 窗口；琥珀 / 红点 = slight / changed；点击点显示该格画面和 `defect · where`。
- 一行说明 = `reason_zh`。
- 窗口条可拖动（长度固定），"恢复自动"。接口：`PATCH /api/shots/{id}/video/window {"start": x | null}` 写入当前激活任务的 `params.window_override`。
- 成片页徽章：`N 个镜头逐帧核对 · M 个镜头自动截取保真片段 · K 次重拍`。
- 导演手记：测量完成时记一条，含 `reason_zh`。
- 沿用 `docs/DESIGN.md` 的色板与状态色。

## 8. 验证

### 阶段 0（离线，零视频生成费用）

`backend/scripts/eval_fidelity.py`：只读打开真实库，对全部已成功的真实视频（非 Mock）跑测量与选择，结果写到指定输出目录（不写库）：

- `results.json`：每段的 fidelity、旧 qc、新窗口。
- `label.html`：盲标页面。逐段播放视频（file:// 相对路径），先标注「可用 / 局部可用（填问题起止秒）/ 不可用」，提交后才显示 AI 曲线与窗口。标注存 localStorage，可"复制全部标注 JSON"。
- `score_fidelity.py labels.json results.json` 输出：曲线与人工一致率、问题起点误差中位数、能救回段数、误救段数、旧规则 vs 新规则的"建议重拍"段数。

进入阶段 1 的标准：误救 ≈ 0 且能救回 ≥ 3 段；否则只做第 6 节校准。

### 阶段 1–3

后端接入 → 界面 → 用 MiniMax 768P 真实拍一支（预算需用户确认），录演示，填写第 0 节数据。

## 9. 风险

| 风险 | 对策 |
|---|---|
| 九宫格每格分辨率低 | 只判轮廓 / 颜色层次 / 部件；细节由首帧质检负责 |
| 模型分类噪声 | 中值平滑 + 阶段 0 标注定阈值 |
| 起点后移，首帧与审核首帧不同 | 起点靠前优先；界面显示窗口实际首帧 |
| 问题在片段中段 | 如实判重拍并定位秒数 |
| 多拍 1 秒的费用 | 只对商品镜头；用阶段 0 数据核算 |
