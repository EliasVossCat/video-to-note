"""Regression tests for evidence, retry behavior and file lifecycle."""

import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import urllib.error
import zipfile
from email.message import Message
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import benchmark_asr
import evidence
import fetch_douyin
import fetch_web
import from_srt
import grab_frames
import ingest
import ingest_yunx
import ingest_zhihu
import submit_yunx
import paths
import storage
from source_card import CARD_NAME

SRT = "1\n00:00:01,165 --> 00:00:04,400\nfirst\n\n2\n00:00:02,000 --> 00:00:03,000\nsecond\n"
BILI = "https://www.bilibili.com/video/BV1xx411c7mD"


class Regressions(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("V2N_", "NOTE_"))}
        self.env.update(VIDEO2NOTE_HOME=str(self.root / "app"), PYTHONUTF8="1")

    def file(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def cli(self, name, *args, ok=True):
        call = subprocess.run([sys.executable, str(SCRIPTS / name), *map(str, args)],
                              env=self.env, capture_output=True, encoding="utf-8", timeout=30)
        self.assertEqual(call.returncode == 0, ok, call.stdout + call.stderr)
        return call

    def test_srt_key_and_true_subtitle_end(self):
        srt = self.file("中文.srt", SRT)
        one, two = self.root / "one", self.root / "two"
        for seed, out in (("1", one), ("2", two)):
            self.env["PYTHONHASHSEED"] = seed
            self.cli("from_srt.py", srt, "--out-dir", out, "--srt")
        a, b = map(evidence.verify, (one, two))
        self.assertEqual(a["source_key"], b["source_key"])
        self.assertEqual(a["revision"], b["revision"])
        self.assertEqual(a["segments"][0]["start"], 1.165)
        self.assertEqual(a["transcript_end"], 4.4)
        self.assertIsNone(a["duration"])
        self.assertEqual(2, len(a["segments"]))

    def test_cli_vtt_reuses_package_and_keeps_handwritten_card(self):
        path = self.file("captions.vtt", "WEBVTT\n\nNOTE comment\nignored\n\ncue-a\n"
                         "00:00.125 --> 00:04.750 align:start\nwords\n")
        out = self.root / "package"
        cmd = ("run", path, "--out-dir", out, "--card", "--source-url", BILI + "?p=2&spm_id_from=x")
        self.cli("ingest.py", *cmd)
        result = evidence.verify(out)
        self.assertEqual(result["source_key"], "bilibili:BV1xx411c7mD:p2")
        self.assertEqual(result["segments"][0]["start"], .125)
        self.assertIn("?p=2&t=0", (out / CARD_NAME).read_text(encoding="utf-8"))
        (out / CARD_NAME).write_text("edited", encoding="utf-8")
        self.assertIn("复用", self.cli("ingest.py", *cmd).stdout)
        self.assertEqual("edited", (out / CARD_NAME).read_text(encoding="utf-8"))
        (out / "transcript.srt").write_text("changed", encoding="utf-8")
        self.cli("ingest.py", "verify", out, ok=False)
        self.cli("ingest.py", *cmd)
        self.cli("ingest.py", "verify", out / "evidence.json")

    def test_resume_publish_without_reacquiring(self):
        path = self.file("captions.srt", SRT)
        args = SimpleNamespace(source=str(path), source_url=None, out_dir=self.root / "out", title=None,
                               language="zh", model=None, device="auto", ocr=False, force_asr=False,
                               refresh=False, card=False)
        with patch.object(paths, "HOME", self.root / "app"):
            with patch.object(ingest, "install", side_effect=OSError("synthetic interruption")):
                with self.assertRaises(OSError):
                    ingest.produce(args)
            with patch.object(ingest, "acquire", side_effect=AssertionError("acquired again")):
                ingest.produce(args)
        self.assertEqual(evidence.verify(args.out_dir)["stats"]["segments"], 2)

    def test_refresh_retains_verified_previous_revision(self):
        path = self.file("captions.srt", SRT)
        out = self.root / "out"
        cmd = ("run", path, "--out-dir", out)
        self.cli("ingest.py", *cmd)
        first = evidence.verify(out)
        path.write_text(SRT.replace("first", "revised"), encoding="utf-8")
        self.cli("ingest.py", *cmd, "--refresh")
        second = evidence.verify(out)
        old = evidence.verify(out / ".revisions" / first["revision"])
        self.assertNotEqual(second["revision"], old["revision"])
        self.assertEqual("first", old["segments"][0]["text"])

    def test_subtitle_priority_and_part_identity(self):
        info = {"id": "BV1xx411c7mD_p2", "subtitles": {
            "danmaku": [{"ext": "xml", "data": "chat"}],
            "ai-zh": [{"ext": "srt", "data": SRT}],
            "zh-CN": [{"ext": "srt", "data": SRT}],
            "en": [{"ext": "srt", "data": SRT}],
        }}
        options = ingest.subtitle_options(info, "zh")
        self.assertEqual([option[-1] for option in options], ["platform-subtitles", "platform-auto-subtitles"])
        self.assertEqual(ingest.bili_identity(info, BILI + "?p=2"), BILI + "?p=2")
        with self.assertRaises(ValueError):
            ingest.bili_identity(info, BILI)
        with self.assertRaisesRegex(ValueError, "互动视频"):
            ingest.bili_identity({**info, "_type": "multi_video"}, BILI + "?p=2")
        self.assertFalse(ingest.usable_track(SRT, 250))
        self.assertTrue(ingest.usable_track(SRT, 4.4))

    def test_bilibili_403_retains_part_in_local_fallback(self):
        class DownloadError(Exception):
            pass

        dl = MagicMock()
        dl.return_value.__enter__.return_value.extract_info.side_effect = [
            {"id": "BV1xx411c7mD_p2", "duration": 4.4},
            DownloadError("unable to download video data: HTTP Error 403: Forbidden"),
        ]
        modules = {"yt_dlp": SimpleNamespace(YoutubeDL=dl), "yt_dlp.utils": SimpleNamespace(DownloadError=DownloadError)}
        url = BILI + "?p=2"
        args = SimpleNamespace(force_asr=False, language="zh", title=None)
        work = self.root / "out"
        with patch.dict(sys.modules, modules):
            with self.assertRaisesRegex(ValueError, r"下载音轨失败.*HTTP 403.*\?p=2"):
                ingest.bili_download(url, self.root / "cache", work, args)
        self.assertFalse((work / "evidence.json").exists())
        self.cli("ingest.py", "run", self.file("clip.srt", SRT), "--out-dir", work, "--source-url", url)
        self.assertEqual(evidence.verify(work)["source_key"], "bilibili:BV1xx411c7mD:p2")

    def test_metadata_is_canonical_and_distinguishes_bili_parts(self):
        self.assertNotEqual(paths.key_for_url(BILI), paths.key_for_url(BILI + "?p=2"))
        self.assertEqual(evidence.source_url(BILI + "?p=2&vd_source=x"), BILI + "?p=2")
        self.assertEqual(evidence.source_url("https://example.com/a?id=1&token=secret&utm_source=share"),
                         "https://example.com/a?id=1")

    def test_archive_does_not_break_evidence_paths(self):
        path = self.file("captions.srt", SRT)
        root = self.root / "evidence"
        out = root / "bundle"
        from_srt.ingest(path, out, subtitles=True)
        just_before_write = out.stat().st_mtime - 0.001
        with patch.object(storage.time, "time", return_value=just_before_write):
            storage.archive(root, 0, True)
        self.assertTrue((root / "bundle.zip").is_file())
        self.assertEqual(evidence.verify(out)["stats"]["segments"], 2)
        with zipfile.ZipFile(root / "bundle.zip") as archive:
            self.assertIsNone(archive.testzip())

    def test_storage_uses_registered_unchanged_files_only(self):
        relative = "managed/incoming"
        registered = self.file(relative + "/used.wav", "used")
        replaced = self.file(relative + "/replaced.wav", "old")
        unregistered = self.file(relative + "/keep.wav", "no")
        downloads = self.file("Downloads/keep.wav", "also no")
        directory = self.root / "proof" / "bundle"
        from_srt.ingest(self.file("captions.srt", SRT), directory)
        self.env["V2N_EVIDENCE_ROOT"] = str(directory.parent)
        options = ("--root", self.root / "managed")
        for item in (registered, replaced):
            self.cli("storage.py", *options, "register", item, "--evidence", directory / "evidence.json")
        replaced.write_text("a different file", encoding="utf-8")
        output = self.cli("storage.py", *options, "plan", "--days", "0").stdout
        self.assertIn("used.wav", output)
        self.assertNotIn("replaced.wav", output)
        self.assertNotIn("keep.wav", output)
        self.cli("storage.py", *options, "gc", "--days", "0", "--apply")
        self.assertFalse(registered.exists())
        for item in (replaced, unregistered, downloads):
            self.assertTrue(item.exists())

    def test_vault_collision_and_precise_identity(self):
        a = self.file("vault/notes/same.md", "---\ntype: source\nsource_key: 'id:10'\n---\n")
        b = self.file("vault/notes/same_2.md", "keep")
        card = self.file("card.md", "---\ntype: source\nsource_key: 'id:1'\ntitle: same\n---\n")
        argv = ("--card", card, "--vault", self.root / "vault", "--dir", "notes", "--index")
        dry = self.cli("to_vault.py", *argv, "--dry-run")
        self.assertIn("same_3.md", dry.stdout)
        self.cli("to_vault.py", *argv)
        self.assertIn("id:10", a.read_text(encoding="utf-8"))
        self.assertEqual(b.read_text(encoding="utf-8"), "keep")
        self.assertTrue(a.with_name("same_3.md").is_file())
        self.cli("to_vault.py", *argv, ok=False)

    def test_concurrent_vault_import_has_one_winner(self):
        vault = self.root / "vault"
        vault.mkdir()
        card = self.file("card.md", "---\ntype: source\nsource_key: local:x\ntitle: same\n---\n")
        command = [sys.executable, str(SCRIPTS / "to_vault.py"), "--card", str(card),
                   "--vault", str(vault), "--dir", "notes"]
        with subprocess.Popen(command, env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as first:
            with subprocess.Popen(command, env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as second:
                first.communicate(timeout=25)
                second.communicate(timeout=25)
        self.assertEqual(sorted([first.returncode, second.returncode]), [0, 1])
        self.assertEqual(len(list(vault.rglob("*.md"))), 1)

    def test_zhihu_card_marks_scope_unknown_and_preserves_image_checksum(self):
        package = self.root / "article.zip"
        with zipfile.ZipFile(package, "w") as archive:
            archive.writestr("Article/article.md", "---\ntitle: 'Some title'\nsource: https://zhuanlan.zhihu.com/p/123\n---\n\n"
                             "A single available paragraph.\n\n![some](assets/chart.png)")
            archive.writestr("Article/assets/chart.png", b"example image")
        out = self.root / "output"
        result = ingest_zhihu.ingest(package, out, card=True)
        self.assertEqual(result["source_key"], "zhihu:article:123")
        self.assertEqual(result["coverage"]["status"], "unknown")
        self.assertIn("范围待核实", (out / CARD_NAME).read_text(encoding="utf-8"))
        self.assertEqual(evidence.verify(out)["stats"]["images"], 1)
        (out / result["images"][0]["local"]).write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "图片"):
            evidence.verify(out)

    def test_web_clipper_template_keeps_capture_method_and_source(self):
        template = json.loads((SCRIPTS.parent / "examples/web-clipper.json").read_text(encoding="utf-8"))
        variables = {"{{title}}": "Clipped article",
                     "{{url}}": "https://zhuanlan.zhihu.com/p/123?utm_source=test",
                     "{{author}}": "Author", "{{published}}": "2026-12-01"}
        fields = {prop["name"]: variables.get(prop["value"], prop["value"]) for prop in template["properties"]}
        lines = [f"{key}: {json.dumps(value)}" for key, value in fields.items()]
        note = self.file("clipper.md", "\n".join(["---", *lines, "---", "", "The original article."]))
        out = self.root / "clipped"
        self.cli("ingest.py", "run", note, "--out-dir", out)
        result = evidence.verify(out)
        self.assertEqual(result["method"], "obsidian-web-clipper")
        self.assertEqual(result["source_key"], "zhihu:article:123")
        self.assertEqual(result["published_at"], "2026-12-01")
        self.assertEqual(result["author"], "Author")

    def test_web_falls_back_when_first_html_has_no_article(self):
        module = SimpleNamespace(fetch_url=lambda _: "x" * 5000,
                                 extract=lambda source, **_k: "Full body" if source == "rendered" else "")
        playwright = MagicMock()
        browser = playwright.sync_playwright.return_value.__enter__.return_value.chromium.launch.return_value
        page = browser.new_context.return_value.new_page.return_value
        page.content.return_value = "rendered"
        page.url = "https://example.com/article"
        page.goto.return_value.status = 200
        with patch.dict(sys.modules, {"trafilatura": module, "playwright.sync_api": playwright}):
            self.assertEqual(fetch_web.extract_article("x", "https://example.com")[1], [])
            article, method, _ = fetch_web.fetch_article("https://example.com")
            self.assertEqual((method, article[1]), ("playwright", ["Full body"]))
            with patch.object(fetch_web, "fetch_article", return_value=(("", [], []), "http", "https://example.com")):
                with self.assertRaisesRegex(ValueError, "未抽取"):
                    fetch_web.ingest("https://example.com", self.root / "empty")
        self.assertFalse((self.root / "empty/evidence.json").exists())

    def test_model_resolution_falls_back_when_configured_missing(self):
        """只装了 base、配置却是 turbo 时，应回退到已装模型而不是失败。"""
        with tempfile.TemporaryDirectory() as tmp:
            models = Path(tmp) / "models"
            base = models / "faster-whisper-base"
            base.mkdir(parents=True)
            for name in ("config.json", "model.bin", "tokenizer.json"):
                (base / name).write_bytes(b"x")
            cfg = {"model": "turbo", "model_dir": str(models)}
            with patch.object(paths, "load", return_value=cfg), \
                 patch.object(paths, "models_dir", return_value=models):
                resolved = paths.resolve_model()
            self.assertEqual(Path(resolved).name, "faster-whisper-base")

    def test_model_checksum_required_and_checked(self):
        name = "faster-whisper-base"
        files = [self.file(f"bundle/models/{name}/{item}", f"fixture {item}") for item in paths.MODEL_FILES]
        checks = [f"{hashlib.sha256(file.read_bytes()).hexdigest()}  {file.relative_to(self.root / 'bundle').as_posix()}"
                  for file in files]
        self.file("bundle/SHA256SUMS.txt", "0" * 64 + checks[0][64:] + "\n" + "\n".join(checks[1:]))
        args = ("offline", "--from", self.root / "bundle")
        self.cli("setup.py", *args, ok=False)
        self.assertFalse((self.root / "app/models" / name).exists())
        self.file("bundle/SHA256SUMS.txt", "\n".join(checks))
        (self.root / "anchor").mkdir()
        self.env["VIDEO2NOTE_HOME"] = str(self.root / "anchor" / ".." / "app")
        self.cli("setup.py", *args)
        self.cli("setup.py", *args)
        self.assertTrue(paths.model_ready(self.root / "app/models" / name))

    def test_cloud_task_failure_is_not_lost_after_later_success(self):
        db_path = self.root / "yunx.db"
        audio = self.file("audio.wav", "synthetic")
        with sqlite3.connect(db_path) as db:
            db.execute("CREATE TABLE download_task(id,platform,fileName,savePath,status,totalSize,downloadedSize)")
            db.executemany("INSERT INTO download_task VALUES (?,'video_fixture','a.wav',?,3,1,1)",
                           [(1, str(audio)), (2, str(audio))])
        db.close()
        args = SimpleNamespace(state=self.root / "state.json", model=None, limit=20, dry_run=False,
                               reprocess=None, source_url=None)
        directory = self.root / "results"
        observed = []

        def fake(media, out, _args, **_kwargs):
            observed.append(out.name)
            if observed == ["yunx-1"]:
                raise RuntimeError("synthetic failure")
            evidence.publish(out, {"title": "fixture", "method": "mock", "segments": [{"start": 0, "end": 1, "text": "a"}]},
                             input_path=media)

        with patch.object(ingest_yunx, "transcribe", side_effect=fake):
            self.assertEqual(ingest_yunx.process(args, self.root, directory), 1)
            self.assertEqual(ingest_yunx.process(args, self.root, directory), 0)
        self.assertEqual(observed, ["yunx-1", "yunx-2", "yunx-1"])

    def test_yunx_bridge_sends_bv_and_rejects_unsupported_parts(self):
        request = submit_yunx.bridge_request(BILI + "?p=1&spm_id_from=test", "", "", 80, "audio")
        self.assertEqual(request[0], "/bili")
        self.assertEqual(request[1], {"bvid": "BV1xx411c7mD", "pageUrl": BILI,
                                     "qn": 80, "mode": "audio", "title": ""})
        with patch.object(submit_yunx, "discover") as discover:
            for invalid in ([BILI + "?p=2"], [BILI + "?p="], [BILI, "--watch"]):
                with patch.object(sys, "argv", ["submit_yunx.py", *invalid]):
                    with self.assertRaises(SystemExit) as raised:
                        submit_yunx.main()
                    self.assertEqual(raised.exception.code, 2)
            discover.assert_not_called()

    def test_yunx_source_only_attaches_to_the_explicit_task(self):
        audio = self.file("audio.wav", "synthetic")
        jobs = [(42, "video_bili", "first.wav", str(audio)), (43, "video_bili", "parallel.wav", str(audio))]
        args = SimpleNamespace(state=self.root / "state.json", model=None, limit=20, dry_run=False,
                               reprocess=42, source_url=BILI + "?p=2")
        directory = self.root / "results"
        with patch.object(ingest_yunx, "read_jobs", return_value=jobs), patch.object(ingest_yunx, "transcribe") as transcribe:
            self.assertEqual(ingest_yunx.process(args, self.root, directory), 0)
            transcribe.assert_called_once_with(audio, directory / "yunx-42", args, title="first", url=BILI + "?p=2")
        self.cli("ingest_yunx.py", "--db", self.root, "--source-url", BILI, ok=False)

    def test_media_selection_avoids_ambiguous_results(self):
        self.assertEqual(fetch_douyin.work_url("分享 https://v.douyin.com/AbC/ 。"), "https://v.douyin.com/AbC/")
        one = "https://cdn.douyinvod.com/media-audio/a"
        two = "https://cdn.douyinvod.com/media-audio/b"
        self.assertEqual(fetch_douyin.pick([one, two]), (None, None, None))
        self.assertEqual(fetch_douyin.pick([one])[2], "single_candidate")

    def test_douyin_mobile_share_resolves_to_canonical_work(self):
        work_id = "7675706162171448622"
        short = "https://v.douyin.com/share-code/"
        mobile = f"https://www.iesdouyin.com/share/video/{work_id}/?share_source=copy"
        canonical = f"https://www.douyin.com/video/{work_id}"
        self.assertEqual(ingest.identify(mobile), ("douyin", canonical))
        self.assertEqual(fetch_douyin.work_url(short + "?token=secret"), short)
        self.assertIsNone(fetch_douyin.share_url("https://example.com/?u=https://www.douyin.com/video/" + work_id))
        hits = []
        page = SimpleNamespace(url="")
        visited = []

        def navigate(url, *, wait_until, timeout):
            visited.append((url, wait_until))
            page.url = mobile if url == short else canonical
            hits.append("preview-media" if url == short else "work-media")
            return SimpleNamespace(status=200)

        page.goto = navigate
        self.assertEqual(fetch_douyin.load_work(page, short, hits), canonical)
        self.assertEqual(visited, [(short, "domcontentloaded"), (canonical, "commit")])
        self.assertEqual(hits, ["work-media"])

    def test_douyin_stops_when_public_page_requires_access(self):
        page = SimpleNamespace(goto=lambda *_a, **_kw: SimpleNamespace(status=403))
        with self.assertRaisesRegex(fetch_douyin.AccessUnavailable, "HTTP 403"):
            fetch_douyin.load_work(page, "https://v.douyin.com/share-code/", [])

    def test_douyin_resolves_standard_redirect_before_browser(self):
        short = "https://v.douyin.com/share-code/"
        work_id = "7675706162171448622"
        headers = Message()
        headers["Location"] = f"https://www.iesdouyin.com/share/video/{work_id}/?from=share"
        moved = urllib.error.HTTPError(short, 302, "Found", headers, None)
        denied = urllib.error.HTTPError(short, 403, "Forbidden", Message(), None)
        with patch.object(fetch_douyin.urllib.request, "build_opener") as opener:
            opener.return_value.open.side_effect = [moved, denied, urllib.error.URLError("offline")]
            self.assertEqual(fetch_douyin.resolve_share_redirect(short), f"https://www.douyin.com/video/{work_id}")
            with self.assertRaisesRegex(fetch_douyin.AccessUnavailable, "HTTP 403"):
                fetch_douyin.resolve_share_redirect(short)
            self.assertIsNone(fetch_douyin.resolve_share_redirect(short))

    def test_douyin_collects_media_when_dom_content_loaded_stalls(self):
        class BrowserTimeout(Exception):
            pass

        runtime = MagicMock()
        browser = runtime.return_value.__enter__.return_value.chromium.launch.return_value
        page = browser.new_context.return_value.new_page.return_value
        page.url = "https://www.douyin.com/video/7675706162171448622"
        page.goto.return_value.status = 200
        page.title.return_value = "测试作品"
        page.evaluate.return_value = "Browser"
        media = "https://test.douyinvod.com/media-audio/example"
        page.locator.return_value.evaluate_all.return_value = {"url": "", "duration": 30}

        def wait_for_response(event, *, predicate, timeout):
            self.assertEqual(event, "response")
            image = SimpleNamespace(url="https://test.douyinpic.com/cover", status=200, headers={"content-type": "image/jpeg"})
            response = SimpleNamespace(url=media, status=200, headers={"content-type": "audio/mp4"})
            self.assertFalse(predicate(image))
            self.assertTrue(predicate(response))
            page.on.call_args.args[1](response)
            return response

        page.wait_for_event.side_effect = wait_for_response
        module = SimpleNamespace(sync_playwright=runtime, TimeoutError=BrowserTimeout)
        with patch.dict(sys.modules, {"playwright.sync_api": module}):
            hits, _, work, player, _ = fetch_douyin.capture(page.url)
        self.assertEqual((hits, work, player["duration"]), ([media], page.url, 30))
        page.wait_for_load_state.assert_not_called()
        browser.close.assert_called_once()

    def test_benchmark_counts_character_edits_and_checks_manifest(self):
        normalize = lambda value: benchmark_asr.normalize(value, lambda text: text)
        self.assertEqual(normalize("语音。Ａ １２！"), "语音a12")
        self.assertEqual(benchmark_asr.edit_distance("语音测试", "语音的试验"), 2)
        self.assertEqual(benchmark_asr.edit_distance("样本", ""), 2)
        self.file("clip.wav", "fixture")
        line = '{"id":"sample","audio":"clip.wav","text":"一个样本"}\n'
        manifest = self.file("case.jsonl", line)
        self.assertEqual(list(benchmark_asr.manifest_rows(manifest)),
                         [("sample", self.root / "clip.wav", "一个样本")])
        manifest.write_text(line * 2, encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "样本 ID 重复"):
            list(benchmark_asr.manifest_rows(manifest))

    def test_frame_time_parsing(self):
        self.assertEqual(grab_frames.parse_time("83.5"), 83.5)
        self.assertEqual(grab_frames.parse_time("00:01:23.500"), 83.5)
        with self.assertRaises(ValueError):
            grab_frames.parse_time("NaN")

    def test_ingest_douyin_does_not_force_headless(self):
        """统一入口必须保留 fetch_douyin 的有头重试，不能写死 --headless-only。"""
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp)
            (cache / "audio.m4a").write_bytes(b"abc")
            (cache / "capture.json").write_text(json.dumps({
                "file": "audio.m4a", "bytes": 3,
                "page": "https://www.douyin.com/video/123",
                "title": "t", "expected_duration": 1.5,
            }), encoding="utf-8")
            calls = []
            with patch.object(ingest, "module", side_effect=lambda *a: calls.append(a)):
                ingest.douyin_download("https://www.douyin.com/video/123", cache)
        self.assertEqual(len(calls), 1)
        args = list(calls[0])
        self.assertNotIn("--headless-only", args)
        self.assertIn("--out", args)

    def test_douyin_error_message_classifies_causes(self):
        """报错要带真实原因，并能区分“浏览器没装”和“网络重置”。"""
        missing = fetch_douyin.describe_open_error(Exception("Executable doesn't exist at C:/x"))
        network = fetch_douyin.describe_open_error(Exception("Page.goto: net::ERR_CONNECTION_CLOSED"))
        timeout = fetch_douyin.describe_open_error(TimeoutError("timed out"))
        self.assertIn("setup.py playwright", missing)
        self.assertIn("网络", network)
        self.assertIn("ERR_CONNECTION_CLOSED", network)
        self.assertIn("超时", timeout)



if __name__ == "__main__":
    unittest.main(verbosity=2)
