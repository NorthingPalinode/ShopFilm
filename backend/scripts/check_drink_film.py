"""Offline checks. Run from backend with `uv run --no-sync python scripts/check_drink_film.py --ffprobe PATH`."""
from __future__ import annotations

import argparse
import asyncio
import io
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from sqlalchemy import select

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

# Set the storage and select all four mocks before importing the app or reading its model settings.
TEMP_STORAGE = tempfile.TemporaryDirectory(prefix="shopfilm-drink-check-")
STORAGE = Path(TEMP_STORAGE.name)
os.environ["SHOPFILM_STORAGE"] = str(STORAGE)
os.environ["MOCK_VIDEO_DELAY_SEC"] = "0"
(STORAGE / "model_settings.json").write_text(json.dumps({"active": {
    slot: f"preset_mock_{slot}" for slot in ("llm", "image", "video", "tts")
}}), encoding="utf-8")

from app.db import Base, engine, session_scope
from app.main import app
from app.models import CreativeBrief, GenerationTask, MediaAsset, Shot, now
from app.services import critic, director, ops, process_qc, render, shop, shot_recipes, subtitles, templates, video_qc
from app.services.bootstrap_assets import SFX_SPECS, sfx_path
from app.services.media import probe, register_asset, run_ffmpeg
from app.services.model_registry import ModelProfile
from app.services.providers import video
from app.services.providers.image import MockImage
from app.services.providers.tts import MockTTS
from app.services.worker import Worker

logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("fontTools").setLevel(logging.WARNING)


def brief(name="柠檬冰茶", features="杯中有冰块和柠檬片"):
    return SimpleNamespace(name=name, category="饮品", visual_features=features, shop_name="窗边小店", price_text="16元",
                           promo_text="", selling_points=["现切鲜果", "清爽果香"], ingredients=["柠檬"])


def matcha_brief():
    b = brief("冰抹茶拿铁", "透明竖纹高玻璃杯，上层翠绿抹茶、下层白色牛奶自然渐变分层，顶部大块透明冰块，窗边浅色石面桌")
    b.ingredients = ["抹茶粉", "牛奶"]
    return b


def photo_bytes() -> bytes:
    image = io.BytesIO()
    Image.new("RGB", (360, 640), (167, 206, 186)).save(image, format="PNG")
    return image.getvalue()


class DrinkChecks(unittest.TestCase):
    ffprobe = "ffprobe"
    export_to: Path | None = None

    def test_subtitle_word_breaks_and_karaoke_timing(self):
        examples = [
            ("你看这杯顶上的奶泡和挂壁黑糖，纹路很自然。", "挂壁"),
            ("新品刚刚上架今天只要18 元，欢迎进店试喝。", "18 元"),
            ("新品刚刚上架今天只要22元，欢迎进店试喝。", "22元"),
        ]
        for text, intact in examples:
            for size in (86, 92, 96):
                pages = subtitles._pages(text, [], size)
                f = subtitles.font(round(size * 0.70), "black")
                with self.subTest(text=text, size=size):
                    self.assertTrue(any(intact in page for _, _, page in pages))
                    for _, _, page in pages:
                        self.assertLessEqual(len(page.splitlines()), 2)
                        self.assertTrue(all(f.getlength(line) <= subtitles.LINE_WIDTH for line in page.splitlines()))
        text = "今天新品价格确实是 22 元，第二杯半价，欢迎带朋友到拾光咖啡一起喝。"
        words = [[ch, 0.12 + i * 0.173, 0.12 + (i + 1) * 0.173]
                 for i, ch in enumerate(subtitles.norm_chars(text))]
        line = subtitles.SubLine(0.04, 8.0, text, words, ["第二杯半价"])
        events = [event.split(",", 9) for event in subtitles.build_ass([line]).splitlines()
                  if event.startswith("Dialogue:")]
        pages = subtitles._pages(text, line.keywords, 92)
        times = subtitles.char_times(text, words)
        self.assertGreater(len(events), 1)
        self.assertEqual(len(events), len(pages))
        for index, ((first, last, page), event) in enumerate(zip(pages, events)):
            start = line.start if index == 0 else times[first + int(text[first] == " ")][0]
            self.assertEqual(event[1], subtitles._ts(start))
            if index:
                self.assertEqual(events[index - 1][2], event[1])
            durations = re.findall(r"\\kf?(\d+)", event[-1])
            self.assertEqual(sum(map(int, durations)), round(times[last - 1][1] * 100) - round(start * 100))
            if "第二杯半价" in page:
                self.assertIn(r"\t(", event[-1])

    def test_milk_tea_coverage_and_hand_keyframe(self):
        b = brief("黑糖珍珠鲜奶", "透明杯顶有冰块，黑糖挂杯，杯底有熟珍珠")
        b.category = "饮品"
        b.ingredients = ["鲜奶", "珍珠", "黑糖"]
        allowed = shot_recipes.recipes_for(b, shot_count=5)
        craft = {"brown_sugar_drip", "pearl_drop", "milk_marbling", "milk_tea_ice_drop"}
        self.assertTrue(shot_recipes.is_milk_tea(b))
        self.assertEqual({r.id for r in allowed if r.id in craft and r.ref_mode == "none"}, craft)
        self.assertEqual(shot_recipes.pack_for(brief("珍珠奶茶蛋糕", "")), "dessert")
        for image in (False, True):
            for count in range(3, 9):
                recipes = shot_recipes.recipes_for(b, has_photo=image, shot_count=count)
                plan = shot_recipes.drink_plan(recipes, count)
                signatures = [shot_recipes.framing(r) for r in plan]
                self.assertTrue(all(a != c for a, c in zip(signatures, signatures[1:])))
                self.assertGreaterEqual(len({size for size, _ in signatures}), 3)
                self.assertTrue(any(r.id in craft for r in plan[:-2]))
        b.visual_features = "没有加冰块，透明杯底有熟珍珠"
        self.assertNotIn("milk_tea_ice_drop", {r.id for r in shot_recipes.recipes_for(b)})
        hand = shot_recipes.HAND_PICKUP
        still = SimpleNamespace(recipe=hand.id, shot_type="hero", camera_scale=hand.scale, ref_asset_id="photo",
                                visual_description_zh="商品放在桌面", keyframe_prompt="成品商业静物")
        self.assertIn("首帧必须可见一只自然的手与商品接触", director.keyframe_prompt(still, {}))

    def test_keyframe_duplicate_filter_and_reselection(self):
        scene = Image.new("RGB", (180, 320), "#dcc6a8")
        ImageDraw.Draw(scene).rectangle((60, 95, 122, 245), fill="#533427")
        first = STORAGE / "variety-first.png"
        scene.save(first)
        same = STORAGE / "variety-same.png"
        Image.blend(scene, Image.new("RGB", scene.size, "#fde8bf"), 0.08).save(same)
        different = STORAGE / "variety-different.png"
        scene.rotate(180).transpose(Image.Transpose.FLIP_LEFT_RIGHT).crop((0, 30, 100, 150)).save(different)
        duplicates = critic.duplicate_keyframes([same, different], [first])
        self.assertEqual(duplicates, {0})
        scores = [dict(index=i, product_fidelity=9, text_artifacts=10, intent_match=8, total=9.0)
                  for i in range(2)]
        report = {"best": 0, "scores": scores, "summary": "候选1", "passed": True}
        self.assertEqual(critic.distinct_choice(2, report, duplicates), 1)
        scores[1]["intent_match"] = 4
        self.assertIsNone(critic.distinct_choice(2, report, duplicates))
        self.assertFalse(critic.selection_report(report, 0, duplicates)["passed"])

    def test_keyframe_restart_and_idempotent_enqueue(self):
        Base.metadata.create_all(engine)
        with session_scope() as db:
            p = ops.create_project(db)
            ops.update_brief(db, p, vars(matcha_brief()), lock=True)
            idea = CreativeBrief(project_id=p.id, title="重启恢复检查", style_bible={})
            db.add(idea)
            db.flush()
            p.selected_concept_id = idea.id
            result = asyncio.run(ops.generate_storyboard(db, p))
            running, pending = result[:2]
            previous_start = now()
            first = GenerationTask(project_id=p.id, shot_id=running.id, task_kind="keyframe",
                                   status="running", started_at=previous_start, provider="mock", model_name="mock-pillow")
            second = GenerationTask(project_id=p.id, shot_id=pending.id, task_kind="keyframe")
            db.add_all([first, second])
            db.flush()
            task_ids = first.id, second.id
            sid = running.id
        saved = STORAGE / "keyframes" / f"{sid}_v1_c0.png"
        saved.parent.mkdir(parents=True, exist_ok=True)
        Image.new("RGB", (54, 96), "#6d7b52").save(saved)
        blocked = threading.Event()
        unblock = threading.Event()
        calls = []
        generate = MockImage.generate

        async def slow(mock, prompt, refs, path, ctx):
            calls.append(path)
            blocked.set()
            if not await asyncio.to_thread(unblock.wait, 10):
                raise TimeoutError("mock keyframe was not released")
            await generate(mock, prompt, refs, path, ctx)

        recovered = Worker()
        with patch("app.main.worker", recovered), patch.object(ops, "worker", recovered), patch.object(
            MockImage, "generate", slow
        ), TestClient(app, client=("127.0.0.1", 45123)) as client:
            try:
                self.assertTrue(blocked.wait(10))
                for _ in range(2):
                    same = client.post(f"/api/shots/{sid}/keyframe/regenerate")
                    self.assertEqual(same.raise_for_status().json()["task_id"], task_ids[0])
                self.assertEqual(client.get(f"/api/tasks/{task_ids[0]}").json()["status"], "running")
            finally:
                unblock.set()
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline:
                states = [client.get(f"/api/tasks/{tid}").json()["status"] for tid in task_ids]
                if all(state in ("succeeded", "failed") for state in states):
                    break
                time.sleep(0.1)
            self.assertEqual(states, ["succeeded", "succeeded"])
        self.assertNotIn(saved, calls)
        with session_scope() as db:
            tasks = list(db.scalars(select(GenerationTask).where(GenerationTask.shot_id == sid)))
            self.assertEqual(len(tasks), 1)
            self.assertEqual(tasks[0].started_at, previous_start.replace(tzinfo=None))
            asset = db.get(MediaAsset, tasks[0].result_asset_id)
            self.assertEqual(STORAGE / asset.local_path, saved)

    def test_liquid_paths_consistent_across_generation_and_review(self):
        recipes = (shot_recipes.BREW_EXTRACT, shot_recipes.POUR_LAYER, shot_recipes.MILK_MARBLING, shot_recipes.BROWN_SUGAR_DRIP)
        conflicting = "两股液流从双嘴同时流出"
        for recipe in recipes:
            with self.subTest(recipe=recipe.id):
                shot = SimpleNamespace(recipe=recipe.id, camera_scale=recipe.scale, camera_movement=recipe.camera,
                                       shot_type="process", ref_mode="none", ref_asset_id=None, timeline_duration=4,
                                       primary_action=conflicting, end_state=conflicting, visual_description_zh=conflicting,
                                       keyframe_prompt=conflicting, video_prompt=conflicting)
                for prompt in (director.keyframe_prompt(shot, {}), director.video_prompt(shot, {}, generated_seconds=5)):
                    self.assertIn(recipe.liquid_path.instruction, prompt)
                    self.assertNotIn(conflicting, prompt)
        first, second = Path("first.png"), Path("second.png")
        valid = process_qc.FrameCheck(index=2, source_matches=True, flow_matches=True, destination_matches=True, issue="")
        invalid = valid.model_copy(update={"index": 1, "flow_matches": False, "issue": "两股液流"})
        returned = process_qc.ProcessReview(frames=[valid, invalid])
        with patch.object(process_qc, "get_llm_profile", return_value=SimpleNamespace(is_mock=False)), patch.object(
            process_qc, "llm_json", new_callable=AsyncMock, return_value=returned
        ) as vision:
            rule = shot_recipes.BREW_EXTRACT.liquid_path
            self.assertEqual(asyncio.run(process_qc.filter_keyframes([first, second], rule)), [second])
            self.assertIn(rule.instruction, vision.call_args.args[2])
            vision.return_value = process_qc.ProcessReview(frames=[valid])
            with self.assertRaises(process_qc.ProcessCheckError):
                asyncio.run(process_qc.filter_keyframes([first, second], rule))

    def test_rejected_liquid_video_is_never_activated_or_resumed(self):
        Base.metadata.create_all(engine)
        with session_scope() as db:
            project = ops.create_project(db)
            concept = CreativeBrief(project_id=project.id, title="液流质检", style_bible={})
            db.add(concept)
            first = STORAGE / "keyframes" / "liquid-qc-test.png"
            first.parent.mkdir(parents=True, exist_ok=True)
            Image.new("RGB", (32, 48), "#6d7b52").save(first)
            asset = register_asset(db, project.id, "keyframe", first, "test")
            shot = Shot(project_id=project.id, concept_id=concept.id, order_index=0, shot_type="process",
                        recipe=shot_recipes.BREW_EXTRACT.id, keyframe_asset_id=asset.id)
            db.add(shot)
            db.flush()
            task = GenerationTask(project_id=project.id, shot_id=shot.id, task_kind="video",
                                  input_keyframe_asset_id=asset.id, params={"duration": 4})
            db.add(task)
            db.flush()
            project_id, shot_id, task_id = project.id, shot.id, task.id
        provider = SimpleNamespace(name="test", model="test", is_mock=False,
                                   submit=AsyncMock(side_effect=["upstream-1", "upstream-2"]),
                                   poll=AsyncMock(return_value=video.PollResult("succeeded", result_url="test-video")),
                                   fetch=AsyncMock())
        worker = Worker()
        with patch("app.services.worker.get_video_provider", return_value=provider), patch.object(
            process_qc, "filter_keyframes", new_callable=AsyncMock, return_value=[first]
        ), patch.object(process_qc, "verify_video", new_callable=AsyncMock,
                        side_effect=process_qc.ProcessMismatch("两股液流")) as verify:
            asyncio.run(worker._run_task(task_id))
            with session_scope() as db:
                task = db.get(GenerationTask, task_id)
                self.assertEqual(task.status, "failed")
                self.assertTrue(task.params["process_qc_rejected"])
                self.assertIsNone(task.result_asset_id)
                self.assertIsNone(db.get(Shot, shot_id).active_video_task_id)
                self.assertIsNone(worker.resume_video(db, shot_id))
                retry = GenerationTask(project_id=project_id, shot_id=shot_id, task_kind="video", version_no=2,
                                       input_keyframe_asset_id=db.get(Shot, shot_id).keyframe_asset_id)
                db.add(retry)
                db.flush()
                retry_id = retry.id
            asyncio.run(worker._run_task(retry_id))
            self.assertEqual(verify.await_count, 2)
            self.assertEqual(provider.submit.await_count, 2)

    def inspect(self, path: Path) -> dict:
        if shutil.which(self.ffprobe) or Path(self.ffprobe).is_file():
            return json.loads(subprocess.check_output([
                self.ffprobe, "-v", "error", "-show_entries", "format=duration:stream=codec_type,codec_name,width,height,duration",
                "-of", "json", str(path),
            ], text=True))
        # Fallback to bundled imageio-ffmpeg probe when ffprobe binary isn't installed locally
        info = probe(path)
        raw = run_ffmpeg(["-loglevel", "info", "-i", str(path), "-f", "null", "-"])
        streams = []
        if info.get("width") and info.get("height"):
            streams.append({"codec_type": "video", "codec_name": "h264", "width": info["width"],
                            "height": info["height"], "duration": str(info.get("duration", 0))})
        if "Audio:" in raw:
            m = re.search(r"Audio:\s*(\w+)", raw)
            streams.append({"codec_type": "audio", "codec_name": m.group(1) if m else "aac",
                            "duration": str(info.get("duration", 0))})
        return {"format": {"duration": str(info.get("duration", 0))}, "streams": streams}

    def test_recipe_filters_and_palette(self):
        self.assertEqual(shot_recipes._traits(brief()), {"iced", "fruit"})
        self.assertEqual(shot_recipes._traits(brief(features="去冰，无冰块，杯壁无水珠，没有柠檬果粒")), set())
        self.assertEqual(shot_recipes._traits(brief("热奶茶", "看不到热气，没有果肉")), set())
        self.assertEqual(shot_recipes.fruit_detail(brief("青提茶", "没有果粒，但有青提片")), "青提")
        self.assertEqual(shot_recipes.fruit_detail(brief("香橙茶", "没有橙子")), "")
        self.assertEqual(shot_recipes.fruit_detail(brief("葡萄茶", "没有柠檬、葡萄或果肉")), "")
        self.assertEqual(shot_recipes.fruit_detail(brief("香橙茶", "没有鲜果")), "")
        self.assertEqual(shot_recipes.fruit_detail(brief("乌龙茶", "橙色茶汤")), "")
        self.assertEqual(shot_recipes.fruit_detail(brief("草莓茶", "")), "草莓")
        self.assertEqual(shot_recipes.fruit_detail(brief("草莓茶", "杯底有果粒")), "草莓")

        def ids(b, photo=True, count=4):
            return {r.id for r in shot_recipes.recipes_for(b, photo, count)}

        self.assertTrue({"ice_drop", "fruit_splash", "ice_float"} <= ids(brief()))
        self.assertFalse({"ice_drop", "fruit_splash", "ice_float"} & ids(brief("热奶茶", "没有果肉")))
        self.assertEqual(ids(brief(), False), {"ingredient_macro", "fresh_prep"})
        self.assertEqual(ids(brief("茶饮", "杯壁可见冷凝水珠")) & {"ice_drop", "ice_float", "condensation"}, {"condensation"})
        self.assertNotIn("scene_window", ids(brief(), count=4))
        self.assertIn("scene_window", ids(brief(), False, 5))
        self.assertIn("cool", director.drink_style_defaults(brief())["lighting"])
        self.assertIn("warm brown", director.drink_style_defaults(brief("热奶茶", "有热气"))["lighting"])

    def test_layered_and_powder_traits(self):
        self.assertEqual(shot_recipes._traits(matcha_brief()), {"iced", "layered", "powder", "matcha"})
        for features in ("明显分层", "自然渐变", "有清楚层次", "上下两层"):
            self.assertIn("layered", shot_recipes._traits(brief("奶饮", features)))
        b = brief("抹茶拿铁", "没有明显的分层，渐变不明显，不含抹茶粉和可可粉")
        b.ingredients = ["可可粉"]
        self.assertTrue({"layered", "powder"}.isdisjoint(shot_recipes._traits(b)))
        b = brief("鲜奶", "看不到可见的粉末，无上下两层")
        b.ingredients = ["肉桂粉"]
        self.assertTrue({"layered", "powder"}.isdisjoint(shot_recipes._traits(b)))
        b.visual_features = "奶白色"
        self.assertEqual(shot_recipes.powder_detail(b), "肉桂")
        self.assertIn("powder", shot_recipes._traits(brief("黑芝麻奶", "奶白色")))
        self.assertIn("coffee", shot_recipes._traits(brief("桂花燕麦拿铁", "上下分层")))
        self.assertNotIn("coffee", shot_recipes._traits(matcha_brief()))
        for r in shot_recipes.BY_ID.values():
            with self.subTest(recipe=r.id):
                self.assertTrue(r.job)
                self.assertNotRegex(r.action, r"\d")
                self.assertNotRegex(r.motion, r"\d")

    def test_layered_storyboard_and_reference_prompts(self):
        async def build():
            b = matcha_brief()
            concept = SimpleNamespace(title="清爽饮品", theme="分层", hook="现刷抹茶", script_summary="从现刷工艺到真实成品",
                                      style_bible={"lighting": "从画面左侧窗户照入的主光"})
            expected_4 = ["matcha_whisk", "pour_layer", "bar_hero", "pull_back_outro"]
            expected_5 = ["matcha_whisk", "pour_layer", "bar_hero", "window_hold", "pull_back_outro"]
            shots, set_zh = await director.generate_storyboard(b, concept, 4, True, 13, sound_only=True)
            self.assertEqual([s["recipe"] for s in shots], expected_4)
            self.assertEqual([s["ref_mode"] for s in shots], ["none", "none", "product", "product"])
            self.assertEqual(len({shot_recipes.get(s["recipe"]).job for s in shots}), 4)
            five, _ = await director.generate_storyboard(b, concept, 5, True, 25)
            self.assertEqual([s["recipe"] for s in five], expected_5)
            self.assertEqual([s["ref_mode"] for s in five], ["none", "none", "product", "product", "product"])
            self.assertTrue(all(not s["overlay_badge_text"] for s in five))
            six, _ = await director.generate_storyboard(b, concept, 6, True, 28)
            self.assertEqual(len({shot_recipes.get(s["recipe"]).job for s in six}), 6)
            preset = templates.find("new-light")
            planned, _ = await director.generate_template_storyboard(b, concept, preset, 4, True, 13, sound_only=True)
            self.assertEqual([s["recipe"] for s in planned], expected_4)
            no_photo, _ = await director.generate_storyboard(b, concept, 4, False, 13, sound_only=True)
            self.assertTrue(all(s["ref_mode"] == "none" for s in no_photo))
            self.assertNotIn("bar_hero", [s["recipe"] for s in no_photo])
            for s in shots:
                shot = SimpleNamespace(**s, ref_asset_id="merchant-photo" if s["ref_mode"] == "product" else None,
                                       timeline_duration=s["duration_sec"])
                style = concept.style_bible | {"set": set_zh}
                prompt = director.keyframe_prompt(shot, style, b.visual_features)
                if s["ref_mode"] == "product":
                    for detail in ("图1", "同一容器", "翠绿抹茶", "白色牛奶", "主动更换全新"):
                        self.assertIn(detail, prompt)
                    compact = director.compact_product_keyframe_prompt(shot, style, b.visual_features)
                    self.assertIn("图1", compact)
                elif s["recipe"] == "pour_layer":
                    self.assertIn("marbled clouds", prompt)
                    self.assertNotIn("Do not show the finished drink", prompt)
                elif s["recipe"] == "matcha_whisk":
                    self.assertIn("Do not show the finished drink", prompt)

            # Real LLM custom descriptions must be preserved (not overwritten by static recipe templates)
            custom_shots = [dict(s, recipe="orbit", visual_description_zh=f"定制商业画面{i}：阳光穿透翠绿抹茶",
                                 keyframe_prompt=f"Custom cinematic frame {i} for iced matcha") for i, s in enumerate(shots)]
            fake_result = director.StoryboardOut(set_zh=set_zh, shots=custom_shots)
            with patch.object(director, "_use_real_llm", return_value=True), patch.object(
                director, "llm_json", new_callable=AsyncMock, return_value=fake_result
            ) as llm:
                generated, _ = await director.generate_storyboard(b, concept, 4, True, 13, sound_only=True)
            self.assertEqual([s["recipe"] for s in generated], expected_4)
            self.assertIn("定制商业画面0", generated[0]["visual_description_zh"])
            self.assertIn("matcha_whisk（现刷抹茶·现制工艺） → pour_layer（注入分层·分层过程）", llm.call_args.args[2])

            powdered, _ = await director.generate_storyboard(brief("可可奶", "奶白色，没有分层，含可可粉"), concept)
            self.assertEqual(powdered[0]["recipe"], "powder_fall")
            self.assertIn("可可", powdered[0]["keyframe_prompt"])
            for category in ("甜品", "零售"):
                other = brief("招牌新品", "商品表面有自然光")
                other.category = category
                fallback, _ = await director.generate_storyboard(other, concept)
                self.assertEqual([s["shot_type"] for s in fallback], ["process", "process", "hero", "outro"])
                self.assertTrue(all(s["recipe"] not in expected_4[:2] + ["powder_fall"] for s in fallback))

        asyncio.run(build())

    def test_generated_storyboard_never_passes_unlocked_offer_to_narration(self):
        async def build():
            b = brief("冰美式咖啡", "透明外带杯、圆拱杯盖、黑色吸管")
            concept = SimpleNamespace(title="冰美式上新", theme="新品", hook="现萃一杯", script_summary="介绍冰美式咖啡",
                                      style_bible={})
            for locked, proposed, expected in (
                ("", "冰爽顺口，这杯只要22元。", "冰美式咖啡，欢迎试试"),
                ("16元", "冰爽顺口，第二杯半价。", "冰美式咖啡，16元"),
                ("16元", "冰爽顺口，这杯十六元。", "冰爽顺口，这杯16元。"),
            ):
                with self.subTest(locked=locked, proposed=proposed):
                    b.price_text = locked
                    defaults, _ = await director.generate_storyboard(b, concept, 3)
                    defaults[1].update(narration_text=proposed, subtitle_text="22元", keywords=["22元"])
                    fixture = director.StoryboardOut(shots=defaults)
                    with patch.object(director, "_use_real_llm", return_value=True), patch.object(
                        director, "llm_json", new_callable=AsyncMock, return_value=fixture
                    ) as llm:
                        shots, _ = await director.generate_storyboard(b, concept, 3, aspect_ratio="16:9")
                    self.assertNotIn("22元", llm.call_args.args[2])
                    self.assertEqual(shots[1]["narration_text"], expected)
                    self.assertEqual(shots[1]["subtitle_text"], expected)
                    self.assertEqual(shots[1]["keywords"], [])
                    self.assertTrue(all(not director.fact_issues(s["narration_text"], locked, "") for s in shots))

        asyncio.run(build())

    def test_recipe_catalog_and_non_drink_storyboards(self):
        response = TestClient(app, client=("127.0.0.1", 50000)).get("/api/recipes")
        self.assertEqual(response.status_code, 200)
        catalog = response.json()
        self.assertEqual(len(catalog), len({item["id"] for item in catalog}))
        for pack in ("dessert", "generic"):
            self.assertEqual(
                {item["id"] for item in catalog if pack in item["packs"]},
                {recipe.id for recipe in shot_recipes.PACKS[pack]},
            )
        shared = next(item for item in catalog if item["id"] == "macro_push")
        self.assertEqual(shared["packs"], ["drink", "dessert", "generic"])

        cake = brief("芝士蛋糕", "照片里的切面能看见两层纹理")
        cake.category = "甜品"
        retail = brief("手工陶瓷花瓶", "哑光釉面，正面为弧形")
        retail.category = "零售"
        for product, template_id, expected in (
            (cake, "cake-details", {"dessert_slice", "dessert_overhead", "dessert_outro"}),
            (retail, "retail", {"product_edge", "product_material", "product_front_slide", "product_clean_outro"}),
        ):
            with self.subTest(template=template_id):
                preset = templates.find(template_id)
                concept = SimpleNamespace(script_summary="介绍新品", style_bible=preset["style_bible"])
                with patch.object(director, "_use_real_llm", return_value=False):
                    shots, _ = asyncio.run(director.generate_template_storyboard(product, concept, preset, 4, True, 30))
                self.assertTrue(expected.issubset({shot["recipe"] for shot in shots}))
                self.assertTrue(all(shot["primary_action"] and shot["end_state"] for shot in shots))
        cake.visual_features = "整只蛋糕，切面不可见"
        plan = templates.plan(templates.find("cake-details"), cake, 4, True)
        self.assertEqual(plan[1][1].id, "dessert_surface")

    def test_curated_template_keeps_eligible_shots(self):
        preset = templates.find("summer-cool")
        with_fruit = brief(features="杯中有冰块、柠檬片，杯壁有水珠")
        plan = templates.plan(preset, with_fruit, 4, True)
        self.assertEqual([recipe.id for _, recipe in plan], [shot["id"] for shot in preset["shots"]])
        self.assertEqual([role for role, _ in plan], ["process", "process", "hero", "outro"])

        hot_tea = brief("热红茶", "茶汤清透，杯口有热气")
        hot_tea.ingredients = ["红茶"]
        plan = templates.plan(preset, hot_tea, 4, True)
        allowed = shot_recipes.recipes_for(hot_tea, True, 4)
        self.assertTrue(all(recipe in allowed for _, recipe in plan))
        self.assertTrue(all(recipe.id != "condensation" for _, recipe in plan))

    def test_opening_templates_use_distinct_scenes_and_cuts(self):
        b = brief("手工饼干", "原味饼干放在纸盒里")
        b.category, b.ingredients = "烘焙", ["面粉"]
        prep = templates.find("opening-prep")
        for has_photo in (True, False):
            with self.subTest(has_photo=has_photo):
                plan = templates.plan(prep, b, prep["shot_count"], has_photo)
                self.assertEqual(plan[0][1].id, "shop_prep")
                self.assertEqual(plan[0][1].ref_mode, "none")
        self.assertTrue(all(r.id != "shop_prep" for r in shot_recipes.recipes_for(b)))

        preset = templates.find("opening-perks")
        concept = SimpleNamespace(script_summary="开业活动", style_bible=preset["style_bible"])
        shots, _ = asyncio.run(director.generate_template_storyboard(b, concept, preset, 4, True, 30))
        self.assertEqual(shots[-2]["recipe"], "overhead_product")
        self.assertEqual(shots[-2]["ref_mode"], "product")
        self.assertEqual([shot["transition_in"] for shot in shots], ["", "none", "none", "none"])

        b.raw_prompt = "周六上午十点开业，想用备货花絮介绍手工饼干。"
        concept.style_bible = prep["style_bible"]
        narration = director.TemplateScriptOut(lines=[
            "小店周六上午十点开业", "先给大家看看今天烤的饼干",
            "这就是我们准备好的手工饼干", "欢迎关注小店的开业消息",
        ])
        with patch.object(director, "_use_real_llm", return_value=True), patch.object(
            director, "llm_json", new_callable=AsyncMock, return_value=narration
        ) as llm:
            shots, _ = asyncio.run(director.generate_template_storyboard(b, concept, prep, 4, True, 30))
        self.assertEqual(shots[0]["narration_text"], narration.lines[0])
        self.assertIn(b.raw_prompt, llm.call_args.args[2])
        self.assertIn(prep["description"], llm.call_args.args[2])

    def test_duration_and_storyboard(self):
        async def build():
            b = brief()
            concept = SimpleNamespace(title="清爽饮品", theme="鲜果", hook="鲜果现切", script_summary="原料到成品", style_bible={})
            for count in range(3, 9):
                for end_card in (0, 2):
                    shots, _ = await director.generate_storyboard(b, concept, count, True, 30 - end_card)
                    self.assertEqual(shots[0]["recipe"], "fresh_prep")
                    self.assertEqual(shots[0]["ref_mode"], "none")
                    self.assertEqual(sum(s["duration_sec"] for s in shots), templates.duration_for(count, 30 - end_card))
                    self.assertTrue(15 <= sum(s["duration_sec"] for s in shots) + end_card <= 30)
                    self.assertEqual(shots[-2]["transition_in"], "fade")
                    self.assertEqual(shots[-1]["transition_in"], "fade")
                    self.assertEqual(any(s["recipe"] == "scene_window" for s in shots), count >= 6)
            self.assertFalse(shot_recipes.allows_short_opening("macro_push", 0, "product"))
            self.assertFalse(shot_recipes.allows_short_opening("matcha_whisk", 0, "none"))
            self.assertTrue(shot_recipes.allows_short_opening("ice_drop", 0, "product"))
            self.assertTrue(shot_recipes.allows_short_opening("ice_drop", 0, "none"))  # saved opening
            self.assertFalse(shot_recipes.allows_short_opening("ice_drop", 1, "none"))
            fruit, _ = await director.generate_storyboard(brief("草莓茶", "有草莓片，无冰"), concept, 4)
            self.assertEqual(fruit[0]["recipe"], "fresh_prep")
            self.assertEqual(fruit[0]["ref_mode"], "none")
            self.assertIn("草莓", fruit[0]["keyframe_prompt"])
            custom = {"shots": [{"id": id} for id in ("fresh_prep", "scene_window", "bar_hero", "still_outro")]}
            shots, _ = await director.generate_template_storyboard(b, concept, custom, 4, True, 13, sound_only=True)
            self.assertEqual(sum(s["duration_sec"] for s in shots), 13)
            self.assertNotIn("scene_window", [s["recipe"] for s in shots])
            self.assertTrue(all(not s["narration_text"] and not s["subtitle_text"] for s in shots))
            self.assertTrue(all(s["overlay_badge_text"] for s in shots[:-1]))

        asyncio.run(build())

    def test_crop_quality_check_prompts(self):
        async def check():
            path = STORAGE / "hook-qc.mp4"
            run_ffmpeg(["-f", "lavfi", "-i", "color=s=64x96:r=30:d=5", "-c:v", "libx264", str(path)])
            frame = STORAGE / "hook-qc.png"
            Image.new("RGB", (64, 96), "green").save(frame)
            shot = SimpleNamespace(recipe="ice_drop", title="开场", visual_description_zh=shot_recipes.ICE_DROP.frame,
                                   ref_mode="product")
            profile = SimpleNamespace(is_mock=False, provider_type="fixture")
            still_result = critic.CriticOut(scores=[
                critic.CandScore(index=1, product_fidelity=10, text_artifacts=10, intent_match=4),
                critic.CandScore(index=2, product_fidelity=8, text_artifacts=9, intent_match=7),
            ], best_index=1, summary_zh="测试")
            with patch.object(critic, "get_llm_profile", return_value=profile), patch.object(
                critic, "llm_json", new_callable=AsyncMock, return_value=still_result
            ) as llm:
                report = await critic.critique_keyframes(frame, [frame, frame], shot, "绿色液面")
            self.assertIn("只对比候选实际可见区域", llm.call_args.args[2])
            self.assertIn("整杯中景", llm.call_args.args[2])
            self.assertTrue(report["passed"])
            self.assertEqual(report["best"], 1)

            motion_result = video_qc.VideoQCOut(product_consistency=9, artifacts=10, action_match=9, summary_zh="测试")
            with patch.object(video_qc, "get_llm_profile", return_value=profile), patch.object(
                video_qc, "llm_json", new_callable=AsyncMock, return_value=motion_result
            ) as llm, patch.object(video_qc, "run_ffmpeg", wraps=run_ffmpeg) as ffmpeg:
                await video_qc.check_video(path, frame, shot, "绿色液面")
            self.assertIn("采样范围为成片使用的开场两秒", llm.call_args.args[2])
            self.assertIn("局部飞溅和涟漪属于预期动作", llm.call_args.args[2])
            self.assertEqual([float(call.args[0][1]) for call in ffmpeg.call_args_list], [0.08, 0.44, 0.84, 1.26, 1.84])

        asyncio.run(check())

    def test_provider_payloads_without_network(self):
        async def submit():
            frame = STORAGE / "payload-frame.png"
            Image.new("RGB", (64, 96), "beige").save(frame)
            examples = [(video.ArkSeedanceVideo, "doubao-seedance-2-0"), (video.ArkSeedanceVideo, "doubao-seedance-2-5"),
                        (video.MiniMaxVideo, "MiniMax-H3")]
            for cls, model in examples:
                provider = cls(ModelProfile("check", "video", "check", "test", "test", model,
                                            base_url="https://offline.example", api_key="offline-test-only"))
                for recipe in (shot_recipes.ICE_DROP, shot_recipes.LIGHT_SWEEP):
                    requested = bool(recipe.sfx_hint)
                    shot = SimpleNamespace(recipe=recipe.id, timeline_duration=2, ref_asset_id=None,
                                           ref_mode=recipe.ref_mode, primary_action=recipe.action, end_state=recipe.end_state,
                                           camera_scale=recipe.scale, camera_movement=recipe.camera, video_prompt="")
                    prompt = director.video_prompt(shot, {}, generated_seconds=provider.gen_duration(2), generate_audio=requested)
                    payloads = []

                    async def post(url, **kwargs):
                        payloads.append(kwargs["json"].copy())
                        return httpx.Response(200, json={"id": "offline-task"})

                    with patch.object(httpx.AsyncClient, "post", side_effect=post), patch.object(video, "archive_video_submission") as archive:
                        await provider.submit(prompt, frame, None, provider.gen_duration(2), None, generate_audio=requested)
                    self.assertEqual(payloads[0]["generate_audio"], requested, model)
                    self.assertEqual("不要背景音乐、人声或旁白" in payloads[0]["content"][0]["text"], requested)
                    self.assertEqual(archive.call_args.args[0]["audio_requested"], requested)
                    self.assertGreaterEqual(payloads[0]["duration"], 4)
                if isinstance(provider, video.ArkSeedanceVideo):
                    responses = iter((httpx.Response(400, text="generate_audio is unsupported"),
                                      httpx.Response(200, json={"id": "offline-retry"})))
                    attempts = []

                    async def retry(url, **kwargs):
                        attempts.append(kwargs["json"].copy())
                        return next(responses)

                    with patch.object(httpx.AsyncClient, "post", side_effect=retry), patch.object(video, "archive_video_submission") as archive:
                        await provider.submit("test", frame, None, 4, None, generate_audio=True)
                    self.assertTrue(attempts[0]["generate_audio"])
                    self.assertNotIn("generate_audio", attempts[1])
                    self.assertTrue(archive.call_args.args[0]["audio_requested"])
                    self.assertIsNone(archive.call_args.args[0]["generate_audio_sent"])

        asyncio.run(submit())

    def test_native_silent_missing_and_disabled(self):
        base = render.Segment("fixture", 2, None, "", False, None, None, use_native_audio=True,
                              recipe_sfx=("ice_clink", 0.3))
        for label, audio, enabled in (("native", "sine=frequency=880:sample_rate=44100", True),
                                       ("silent", "anullsrc=r=44100:cl=stereo", True),
                                       ("late", "aevalsrc='if(gt(t,2.2),0.25*sin(2*PI*880*t),0)':s=44100", True),
                                       ("missing", None, True), ("disabled", "sine=frequency=880", False)):
            with self.subTest(label=label):
                clip = STORAGE / f"{label}.mp4"
                args = ["-f", "lavfi", "-i", "color=s=64x96:r=30:d=3"]
                if audio:
                    args += ["-f", "lavfi", "-i", audio, "-c:a", "aac"]
                run_ffmpeg([*args, "-t", "3", "-c:v", "libx264", str(clip)])
                segment = replace(base, source=clip, source_key=label, use_native_audio=enabled)
                native = render._native_audio(segment)
                self.assertEqual(native is not None, label == "native")
                if native:
                    self.assertAlmostEqual(probe(native)["duration"], 2, places=2)
                    with patch.object(render, "run_ffmpeg", side_effect=AssertionError("native cache miss")):
                        self.assertEqual(render._native_audio(segment), native)
                dummy = replace(base, duration=13, recipe_sfx=None, use_native_audio=False)
                out = STORAGE / f"mix-{label}.m4a"
                with patch.object(render, "sfx_path", wraps=sfx_path) as sfx:
                    render._audio_mix([dummy, segment], [0, 13], 15, "warm_cafe", out, [])
                self.assertEqual([call.args[0] for call in sfx.call_args_list], [] if native else ["ice_clink"])
                self.assertAlmostEqual(float(self.inspect(out)["format"]["duration"]), 15, places=2)
        for name in ("ice_clink", "splash", "glass_lift"):
            self.assertIn(name, SFX_SPECS)
            self.assertTrue(sfx_path(name).is_file())
        directory = STORAGE / "recordings"
        directory.mkdir()
        recording = directory / "glass_lift.wav"
        shutil.copyfile(sfx_path("glass_lift"), recording)
        with patch("app.services.bootstrap_assets.RECORDED_SFX_DIR", directory):
            self.assertEqual(sfx_path("glass_lift"), recording)

    def test_quick_export_without_tts(self):
        with TestClient(app, client=("127.0.0.1", 50000)) as client, patch.object(
            MockTTS, "synth", new_callable=AsyncMock, side_effect=AssertionError("纯音效版触发了 TTS")
        ) as tts:
            def body(response):
                self.assertLess(response.status_code, 400, response.text)
                return response.json()

            self.assertTrue(all(p["is_mock"] for p in body(client.get("/api/system/providers")).values()))
            body(client.put("/api/shop", json={"name": "窗边小店", "auto_end_card": True}))
            pid = body(client.post("/api/projects", json={"sound_only": True}))["id"]
            project = f"/api/projects/{pid}"
            body(client.post(f"{project}/assets", files={"files": ("mock.png", photo_bytes(), "image/png")}))
            body(client.put(f"{project}/product-brief", json={**vars(brief()), "lock": True}))
            body(client.post(f"{project}/autopilot"))
            deadline = time.monotonic() + 180
            while time.monotonic() < deadline:
                state = body(client.get(project))
                if not state["project"]["autopilot"]["running"]:
                    break
                time.sleep(0.4)
            self.assertFalse(state["project"]["autopilot"]["running"])
            self.assertFalse(state["project"]["autopilot"]["error"], state["project"]["autopilot"])
            self.assertTrue(state["project"]["sound_only"])
            self.assertTrue(state["project"]["use_native_audio"])
            self.assertEqual([s["duration_sec"] for s in state["shots"]], [3, 3, 3, 3])
            self.assertEqual(state["end_card_seconds"], 3)
            self.assertEqual([s["recipe"] for s in state["shots"]], ["fresh_prep", "ingredient_macro", "bar_hero", "pull_back_outro"])
            self.assertIsNone(state["shots"][0]["ref_url"])
            self.assertIsNone(state["shots"][1]["ref_url"])
            self.assertTrue(state["shots"][2]["ref_url"])
            self.assertEqual(state["shots"][3]["ref_url"], state["shots"][2]["ref_url"])
            self.assertEqual(state["total_duration"] + state["end_card_seconds"], 15)
            self.assertTrue(all(not s["tts_url"] and not s["subtitle_text"] for s in state["shots"]))
            self.assertAlmostEqual(state["preview"]["duration_sec"], 15, places=2)
            jobs = [json.loads(path.read_text(encoding="utf-8")) for path in (STORAGE / "cache" / "mock_video").glob("*.json")]
            self.assertEqual(sum(job["audio_requested"] for job in jobs), 1)
            self.assertTrue(all(job["duration"] >= 5 for job in jobs))

            state = body(client.patch(project, json={"use_native_audio": False}))
            self.assertFalse(state["project"]["use_native_audio"])
            self.assertTrue(state["preview_stale"])
            jid = body(client.post(f"{project}/export", json={"confirmations": {"appearance": True}}))["job_id"]
            deadline = time.monotonic() + 180
            while time.monotonic() < deadline:
                job = body(client.get(f"/api/exports/{jid}"))
                if job["status"] in ("succeeded", "failed"):
                    break
                time.sleep(0.4)
            self.assertEqual(job["status"], "succeeded", job)
            path = STORAGE / job["url"].removeprefix("/media/")
            info = self.inspect(path)
            streams = {s["codec_type"]: s for s in info["streams"]}
            self.assertEqual(streams["audio"]["codec_name"], "aac")
            self.assertEqual((streams["video"]["width"], streams["video"]["height"]), (1080, 1920))
            for value in (info["format"], *streams.values()):
                self.assertAlmostEqual(float(value["duration"]), 15, delta=0.04)
            loudness = run_ffmpeg(["-loglevel", "info", "-i", str(path), "-vn", "-af", "ebur128", "-f", "null", "-"])
            integrated = float(re.findall(r"I:\s*(-?[\d.]+) LUFS", loudness)[-1])
            self.assertAlmostEqual(integrated, -14, delta=1)
            print(f"Mock export ffprobe: {json.dumps(info)} | integrated {integrated} LUFS", flush=True)
            if self.export_to:
                shutil.copyfile(path, self.export_to)
            tts.assert_not_awaited()
            with session_scope() as db:
                p = ops.get_project(db, pid)
                shots = ops.project_shots(db, p)
                self.assertTrue(all(not shot.tts_asset_id for shot in shots))
                self.assertTrue(all(ops.active_video_asset(db, s).is_mock for s in shots))
                hook_task = db.scalar(select(GenerationTask).where(GenerationTask.shot_id == shots[0].id,
                                                                  GenerationTask.task_kind == "keyframe"))
                self.assertEqual(hook_task.input_ref_asset_ids, [])
                self.assertIn("柠檬", hook_task.prompt_used)
                hero_task = db.scalar(select(GenerationTask).where(GenerationTask.shot_id == shots[2].id,
                                                                  GenerationTask.task_kind == "keyframe"))
                self.assertEqual(hero_task.input_ref_asset_ids, [shots[2].ref_asset_id])
                self.assertIn("主动更换全新", hero_task.prompt_used)

    def test_voiced_hook_timing(self):
        async def prepare():
            Base.metadata.create_all(engine)
            with session_scope() as db, patch.object(shop, "active_card", return_value=None):
                p = ops.create_project(db)
                db.flush()
                ops.save_product_image(db, p, photo_bytes())
                ops.update_brief(db, p, vars(brief()), lock=True)
                concept = CreativeBrief(project_id=p.id, title="清爽饮品", style_bible={})
                db.add(concept)
                db.flush()
                p.selected_concept_id = concept.id
                shots = await ops.generate_storyboard(db, p)
                self.assertEqual(shots[0].ref_mode, "none")
                result = await ops.prepare_voice(db, p, expand=True)
                self.assertTrue(all(shot.tts_asset_id for shot in shots))
                self.assertTrue(15 <= result["total_duration"] <= 30)

        asyncio.run(prepare())

    def test_non_product_video_qc_and_compact_overlay(self):
        async def check():
            path = STORAGE / "craft-qc.mp4"
            run_ffmpeg(["-f", "lavfi", "-i", "color=s=64x96:r=30:d=4", "-c:v", "libx264", str(path)])
            frame = STORAGE / "craft-qc.png"
            Image.new("RGB", (64, 96), "green").save(frame)
            shot = SimpleNamespace(recipe="matcha_whisk", title="现刷抹茶", visual_description_zh="茶筅现刷抹茶",
                                   ref_mode="none", camera_movement="缓慢推近", primary_action="刷抹茶")
            profile = SimpleNamespace(is_mock=False, provider_type="fixture")
            res = video_qc.VideoQCOut(product_consistency=9, artifacts=10, action_match=9, summary_zh="过程自然")
            with patch.object(video_qc, "get_llm_profile", return_value=profile), patch.object(
                video_qc, "llm_json", new_callable=AsyncMock, return_value=res
            ) as llm:
                await video_qc.check_video(path, frame, shot, "透明高玻璃杯与冰块")
            prompt = llm.call_args.args[2]
            self.assertIn("不要求展示最终成品杯", prompt)
            self.assertNotIn("透明高玻璃杯与冰块", prompt)

        asyncio.run(check())
        from app.services import overlay
        out = overlay.render_overlay({
            "v": overlay.OVERLAY_VERSION, "subtitle": "", "badge": "", "outro": True,
            "name": "冰抹茶拿铁", "category": "饮品", "price": "22 元", "promo": "", "shop": "时光卡佩",
            "points": ["现刷抹茶", "自然分层"],
        })
        self.assertEqual(out.size, (1080, 1920))

    def test_whole_script_tts_tail_not_truncated(self):
        from app.services.providers.tts import TTSProvider, Token, synth_script

        class CompressedTailTTS(TTSProvider):
            name = "fixture"
            model = "fixture"
            voice = "fixture"
            cache_key = "fixture"
            supports_tokens = True

            async def synth_tokens(self, text: str, raw_path: Path):
                # 4.0s audio: line 1 tone 0.1-1.4s, pause 1.4-2.0s, line 2 tone 2.0-3.65s, trailing silence 3.65-4.0s
                expr = "if(between(t,0.1,1.4)+between(t,2.0,3.65),0.3*sin(2*PI*440*t),0)"
                raw_path.parent.mkdir(parents=True, exist_ok=True)
                run_ffmpeg(["-f", "lavfi", "-i", f"aevalsrc='{expr}':s=24000:d=4.0", "-c:a", "libmp3lame", str(raw_path)])
                # Simulate Doubao seed-tts-2.0 bug: final 3 chars compressed to 60ms each (ends at 2.78s instead of 3.65s!)
                toks = [
                    Token("早", 0.12, 0.42), Token("安", 0.42, 0.72), Token("咖", 0.72, 1.05), Token("啡。", 1.05, 1.38),
                    Token("进", 2.02, 2.30), Token("来", 2.30, 2.60),
                    Token("挺", 2.60, 2.66), Token("舒", 2.66, 2.72), Token("服。", 2.72, 2.78),
                ]
                return raw_path, toks

        async def run():
            clips = await synth_script(CompressedTailTTS(), ["早安咖啡", "进来挺舒服"], STORAGE / "audio" / "tail_test")
            self.assertEqual(len(clips), 2)
            # Line 2 starts around ~1.96s and MUST cover audible speech up to ~3.65s (+0.22s tail -> ~1.8-1.9s),
            # NOT get chopped at 2.78 + 0.25 = 3.03s (~1.07s)!
            self.assertGreaterEqual(clips[1].duration, 1.75)
            self.assertGreaterEqual(clips[1].words[-1][2], 1.55)

        asyncio.run(run())


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--ffprobe", default="ffprobe")
    parser.add_argument("--export-to", type=Path, help="Optionally keep the verified mock export at this path")
    options, test_args = parser.parse_known_args()
    DrinkChecks.ffprobe = options.ffprobe
    DrinkChecks.export_to = options.export_to
    try:
        unittest.main(argv=[sys.argv[0], *test_args], verbosity=2)
    finally:
        engine.dispose()
        TEMP_STORAGE.cleanup()
