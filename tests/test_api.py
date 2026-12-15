import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

import app.db as app_db
from app import main as app_main
from app import services as app_services

TEST_DB = os.path.join(tempfile.gettempdir(), "lingoloop_test.db")
TEST_PORT = 18099
BASE_URL = f"http://127.0.0.1:{TEST_PORT}"


def req_json(method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Content-Type": "application/json"} if body is not None else {}
    req = urllib.request.Request(f"{BASE_URL}{path}", data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8"))


class _FakeHTTPResponse:
    def __init__(self, payload: dict) -> None:
        self._raw = json.dumps(payload).encode("utf-8")

    def read(self) -> bytes:
        return self._raw

    def __enter__(self) -> "_FakeHTTPResponse":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        return None


class LingoLoopApiTests(unittest.TestCase):
    proc: subprocess.Popen | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if os.path.exists(TEST_DB):
            os.remove(TEST_DB)
        env = os.environ.copy()
        env["LINGOLOOP_DB_PATH"] = TEST_DB
        env["LINGOLOOP_ENV_FILE"] = "/tmp/nonexistent_lingoloop_test.env"
        env.pop("GEMINI_API_KEY", None)
        cls.proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(TEST_PORT)],
            cwd="/home/antigravity/lingoloop",
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        for _ in range(30):
            try:
                code, _ = req_json("GET", "/api/health")
                if code == 200:
                    return
            except Exception:
                time.sleep(0.2)
        raise RuntimeError("Test server failed to start")

    @classmethod
    def tearDownClass(cls) -> None:
        if cls.proc:
            cls.proc.terminate()
            cls.proc.wait(timeout=5)
        if os.path.exists(TEST_DB):
            os.remove(TEST_DB)

    def test_01_profile_and_discover(self) -> None:
        code, data = req_json("GET", "/api/profile")
        self.assertEqual(code, 200)
        self.assertEqual(data["profile"]["cefr_level"], "B1")

        code, upd = req_json(
            "PUT",
            "/api/profile",
            {
                "native_lang": "en",
                "target_lang": "yue",
                "cefr_level": "A2",
                "interests": ["cooking", "travel"],
                "onboarding_completed": True,
            },
        )
        self.assertEqual(code, 200)
        self.assertEqual(upd["profile"]["target_lang"], "yue")

        code, disc = req_json("GET", "/api/discover")
        self.assertEqual(code, 200)
        self.assertEqual(len(disc["videos"]), 6)

        code, cook = req_json("GET", "/api/discover?category=cooking")
        self.assertEqual(code, 200)
        self.assertEqual(len(cook["videos"]), 1)
        self.assertEqual(cook["videos"][0]["id"], "hongkong-dimsum")

    def test_02_strict_3_watch_and_3_session_gates(self) -> None:
        seg_id = "taipei-coffee-seg-1"
        code, _ = req_json("POST", f"/api/segments/{seg_id}/progress", {"stage": 2, "buckets": [1, 2]})
        self.assertEqual(code, 403)

        code, _ = req_json("GET", f"/api/exercises/{seg_id}")
        self.assertEqual(code, 403)

        code, r1 = req_json("POST", f"/api/segments/{seg_id}/progress", {"stage": 1, "buckets": list(range(0, 70))})
        self.assertEqual(code, 200)
        self.assertTrue(r1["segment"]["watch2_unlocked"])
        self.assertFalse(r1["segment"]["watch3_unlocked"])

        code, _ = req_json("POST", f"/api/segments/{seg_id}/progress", {"stage": 3, "buckets": [1]})
        self.assertEqual(code, 403)

        code, r2 = req_json("POST", f"/api/segments/{seg_id}/progress", {"stage": 2, "buckets": list(range(0, 70))})
        self.assertEqual(code, 200)
        self.assertTrue(r2["segment"]["watch3_unlocked"])

        code, r3 = req_json("POST", f"/api/segments/{seg_id}/progress", {"stage": 3, "buckets": list(range(0, 70))})
        self.assertEqual(code, 200)
        self.assertTrue(r3["segment"]["practice_unlocked"])

        code, ex = req_json("GET", f"/api/exercises/{seg_id}")
        self.assertEqual(code, 200)
        sessions = ex["sessions"]
        self.assertEqual(len(sessions["1"]["questions"]), 6)
        self.assertEqual(len(sessions["2"]["questions"]), 6)
        self.assertEqual(len(sessions["3"]["questions"]), 6)

        code, _ = req_json("POST", f"/api/exercises/{seg_id}/submit", {"session": 2, "score": 5, "total": 6})
        self.assertEqual(code, 403)

        code, _ = req_json("POST", f"/api/exercises/{seg_id}/submit", {"session": 1, "score": 6, "total": 6})
        self.assertEqual(code, 200)
        code, _ = req_json("POST", f"/api/exercises/{seg_id}/submit", {"session": 2, "score": 5, "total": 6})
        self.assertEqual(code, 200)
        code, s3 = req_json("POST", f"/api/exercises/{seg_id}/submit", {"session": 3, "score": 6, "total": 6})
        self.assertEqual(code, 200)
        self.assertTrue(s3["segment"]["session3_done"])

    def test_03_ingest_long_transcript_auto_segmentation(self) -> None:
        lines = []
        for i in range(13):
            s = i * 20
            m, sec = divmod(s, 60)
            lines.append(f"[{m}:{sec:02d}] Vandaag leren we nieuwe Nederlandse woorden over technologie nummer {i+1}.")
        code, data = req_json(
            "POST",
            "/api/videos/ingest",
            {
                "youtube_url": "https://youtu.be/dQw4w9WgXcQ",
                "target_lang": "nl",
                "category": "tech",
                "transcript_text": "\n".join(lines),
            },
        )
        self.assertEqual(code, 200)
        self.assertGreaterEqual(data["segment_count"], 2)
        self.assertEqual(data["ai_mode"], "fallback")
        self.assertTrue(data["ai_error"])

        code, vid = req_json("GET", f"/api/videos/{data['video_id']}")
        self.assertEqual(code, 200)
        self.assertGreaterEqual(len(vid["segments"]), 2)
        self.assertGreater(len(vid["segments"][0]["vocab"]), 0)

    def test_04_vocab_and_srs_review(self) -> None:
        code, v_res = req_json("GET", "/api/vocab?due_only=true")
        self.assertEqual(code, 200)
        items = v_res["items"]
        self.assertGreater(len(items), 0)

        first_id = items[0]["id"]
        code, rev = req_json("POST", f"/api/vocab/{first_id}/review", {"quality": 4})
        self.assertEqual(code, 200)
        self.assertGreaterEqual(rev["item"]["interval_days"], 1)

    def test_05_gemini_test_endpoint_without_key(self) -> None:
        code, res = req_json("POST", "/api/gemini/test", {"gemini_api_key": "   "})
        self.assertEqual(code, 200)
        self.assertFalse(res["ok"])
        self.assertEqual(res["ai_mode"], "fallback")
        self.assertEqual(res["model"], "gemini-3.5-flash-lite")
        self.assertIn("No Gemini API key", res["message"])

    def test_06_ingest_cache_bypass_and_error_redaction(self) -> None:
        # Without key or force_refresh, starter youtube_id is reused as cached
        code, cached = req_json(
            "POST",
            "/api/videos/ingest",
            {"youtube_url": "https://www.youtube.com/watch?v=M7lc1UVf-VE", "target_lang": "zh-Hans"},
        )
        self.assertEqual(code, 200)
        self.assertTrue(cached["reused"])
        self.assertEqual(cached["ai_mode"], "cached")
        self.assertIsNone(cached["ai_error"])

        # With force_refresh=True, cache is bypassed and fallback ai_error is surfaced
        code, refreshed = req_json(
            "POST",
            "/api/videos/ingest",
            {
                "youtube_url": "https://www.youtube.com/watch?v=M7lc1UVf-VE",
                "target_lang": "zh-Hans",
                "force_refresh": True,
            },
        )
        self.assertEqual(code, 200)
        self.assertFalse(refreshed["reused"])
        self.assertEqual(refreshed["ai_mode"], "fallback")
        self.assertTrue(refreshed["ai_error"])

        # With caller-supplied invalid key, cache is bypassed and key is never leaked in ai_error
        secret_key = "AIzaFakeSecretKeyForTesting987654"
        code, keyed = req_json(
            "POST",
            "/api/videos/ingest",
            {
                "youtube_url": "https://www.youtube.com/watch?v=M7lc1UVf-VE",
                "target_lang": "zh-Hans",
                "gemini_api_key": secret_key,
            },
        )
        self.assertEqual(code, 200)
        self.assertFalse(keyed["reused"])
        self.assertEqual(keyed["ai_mode"], "fallback")
        self.assertTrue(keyed["ai_error"])
        self.assertNotIn(secret_key, keyed["ai_error"])

    def test_07_scenario1_native_source_video_to_target(self) -> None:
        # Scenario 1: Native English learner pastes an English video to learn Dutch
        code, res = req_json(
            "POST",
            "/api/videos/ingest",
            {
                "youtube_url": "https://www.youtube.com/watch?v=Ks-_Mh1QhMc",
                "source_lang": "native",
                "target_lang": "nl",
                "category": "tech",
            },
        )
        self.assertEqual(code, 200)
        self.assertEqual(res["source_lang"], "en")
        self.assertEqual(res["target_lang"], "nl")

        code, vid = req_json("GET", f"/api/videos/{res['video_id']}")
        self.assertEqual(code, 200)
        self.assertEqual(vid["video"]["source_lang"], "en")
        self.assertEqual(vid["video"]["target_lang"], "nl")
        line0 = vid["segments"][0]["lines"][0]
        # Watch 1 (translated_text) is English, Watch 2 (target_text) is Dutch
        self.assertIn("Welcome", line0["translated_text"])
        self.assertIn("Welkom", line0["target_text"])


class GeminiIntegrationUnitTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp_db = Path(tempfile.gettempdir()) / f"lingoloop_unit_{os.getpid()}.db"
        if self._tmp_db.exists():
            self._tmp_db.unlink()
        self._orig_db_path = app_db.DB_PATH
        self._orig_env_path = app_services.ENV_FILE_PATH
        app_db.DB_PATH = self._tmp_db
        app_services.ENV_FILE_PATH = "/tmp/nonexistent_lingoloop_test.env"
        app_db.init_db()

    def tearDown(self) -> None:
        app_db.DB_PATH = self._orig_db_path
        app_services.ENV_FILE_PATH = self._orig_env_path
        if self._tmp_db.exists():
            self._tmp_db.unlink()

    def test_enrich_skips_thought_parts_strips_fences_and_checks_prompt(self) -> None:
        captured: dict = {}
        gemini_payload = {
            "lines": [
                {"line_index": 0, "target_text": "早晨！", "phonetic_text": "zou2 san4!", "translated_text": "Goedemorgen!"},
                {"line_index": 1, "target_text": "飲茶先。", "phonetic_text": "jam2 caa4 sin1.", "translated_text": "Eerst dim sum eten."},
            ],
            "vocab": [
                {
                    "word": "飲茶",
                    "phonetic": "jam2 caa4",
                    "translation": "dim sum eten",
                    "part_of_speech": "verb",
                    "cefr_level": "A2",
                    "line_index": 1,
                    "distractors": ["koffie zetten", "auto rijden", "boek lezen"],
                }
            ],
        }
        api_resp = {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {"thought": True, "text": "Let me analyze Cantonese Jyutping..."},
                            {"text": f"```json\n{json.dumps(gemini_payload, ensure_ascii=False)}\n```"},
                        ]
                    }
                }
            ]
        }

        def fake_urlopen(req, timeout=25):
            captured["headers"] = dict(req.header_items())
            captured["body"] = json.loads(req.data.decode("utf-8"))
            return _FakeHTTPResponse(api_resp)

        lines = [
            {"start_sec": 0, "end_sec": 5, "target_text": "早晨！"},
            {"start_sec": 5, "end_sec": 10, "target_text": "飲茶先。"},
        ]
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "env-secret-key-abc"}):
            with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
                res = app_services.enrich_segment_with_gemini(
                    lines,
                    native_lang="nl",
                    target_lang="yue",
                    cefr_level="A2",
                    api_key_override="   ",
                )

        self.assertEqual(res["ai_mode"], "gemini")
        self.assertIsNone(res["ai_error"])
        self.assertEqual(len(res["lines"]), 2)
        self.assertEqual(captured["headers"].get("X-goog-api-key"), "env-secret-key-abc")
        gen_cfg = captured["body"]["generationConfig"]
        self.assertEqual(gen_cfg.get("responseMimeType"), "application/json")
        prompt_text = captured["body"]["contents"][0]["parts"][0]["text"]
        self.assertIn('"line_index": 0', prompt_text)
        self.assertIn('"line_index": 1', prompt_text)
        self.assertIn("Jyutping with tone numbers", prompt_text)
        self.assertIn("Traditional Chinese", prompt_text)
        self.assertIn("exact substring", prompt_text)
        self.assertIn("strictly in Dutch", prompt_text)

    def test_enrich_validates_schema_and_sanitizes_http_error(self) -> None:
        lines = [{"start_sec": 0, "end_sec": 5, "target_text": "Welkom hier."}]

        # Non-dict JSON triggers fallback with ai_error
        bad_resp = {"candidates": [{"content": {"parts": [{"text": '["not-a-dict"]'}]}}]}
        with mock.patch("urllib.request.urlopen", return_value=_FakeHTTPResponse(bad_resp)):
            res = app_services.enrich_segment_with_gemini(lines, "en", "nl", "A2", api_key_override="key-123")
        self.assertEqual(res["ai_mode"], "fallback")
        self.assertIn("not an object", res["ai_error"])

        # Empty vocab list with valid lines list is accepted as gemini
        ok_empty_vocab = {
            "candidates": [
                {
                    "content": {
                        "parts": [
                            {
                                "text": json.dumps(
                                    {
                                        "lines": [{"line_index": 0, "target_text": "Welkom hier.", "phonetic_text": "", "translated_text": "Welcome here."}],
                                        "vocab": [],
                                    }
                                )
                            }
                        ]
                    }
                }
            ]
        }
        with mock.patch("urllib.request.urlopen", return_value=_FakeHTTPResponse(ok_empty_vocab)):
            res_ok = app_services.enrich_segment_with_gemini(lines, "en", "nl", "A2", api_key_override="key-123")
        self.assertEqual(res_ok["ai_mode"], "gemini")
        self.assertEqual(res_ok["vocab"], [])

        # HTTPError echoing API key must redact key from ai_error
        secret = "AIzaSecretLeakCheck999999"
        err_body = json.dumps({"error": {"message": f"Invalid key {secret} provided"}}).encode("utf-8")
        http_err = urllib.error.HTTPError(
            url="https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent",
            code=400,
            msg="Bad Request",
            hdrs=None,
            fp=io.BytesIO(err_body),
        )
        with mock.patch("urllib.request.urlopen", side_effect=http_err):
            res_err = app_services.enrich_segment_with_gemini(lines, "en", "nl", "A2", api_key_override=secret)
        self.assertEqual(res_err["ai_mode"], "fallback")
        self.assertIn("Gemini HTTP 400", res_err["ai_error"])
        self.assertNotIn(secret, res_err["ai_error"])
        self.assertIn("[REDACTED]", res_err["ai_error"])

    def test_post_gemini_test_endpoint_success_and_redaction(self) -> None:
        ok_resp = {
            "candidates": [
                {"content": {"parts": [{"thought": True, "text": "checking"}, {"text": "OK"}]}}
            ]
        }
        with mock.patch("urllib.request.urlopen", return_value=_FakeHTTPResponse(ok_resp)):
            out = app_main.gemini_test(app_main.GeminiTestRequest(gemini_api_key="test-key-ok"))
        self.assertTrue(out["ok"])
        self.assertEqual(out["ai_mode"], "gemini")
        self.assertEqual(out["model"], "gemini-3.5-flash-lite")

        secret = "AIzaAnotherSecret1234567"
        err_body = json.dumps({"error": {"message": f"API key not valid: {secret}"}}).encode("utf-8")
        http_err = urllib.error.HTTPError(
            url="https://example.com",
            code=403,
            msg="Forbidden",
            hdrs=None,
            fp=io.BytesIO(err_body),
        )
        with mock.patch("urllib.request.urlopen", side_effect=http_err):
            out_fail = app_main.gemini_test(app_main.GeminiTestRequest(gemini_api_key=secret))
        self.assertFalse(out_fail["ok"])
        self.assertEqual(out_fail["ai_mode"], "fallback")
        self.assertNotIn(secret, out_fail["message"])
        self.assertIn("Gemini HTTP 403", out_fail["message"])

    def test_ingest_maps_by_line_index_handles_malformed_and_partial_failure(self) -> None:
        # 2 segments: seg 1 succeeds with out-of-order + malformed vocab line_index, seg 2 falls back
        transcript_lines = []
        for i in range(13):
            s = i * 20
            m, sec = divmod(s, 60)
            transcript_lines.append(f"[{m}:{sec:02d}] Line {i} in Dutch language learning.")

        call_count = {"n": 0}

        def fake_enrich(lines, native_lang, target_lang, cefr_level, api_key_override=None, source_lang=None):
            call_count["n"] += 1
            if call_count["n"] == 1:
                # Reverse order of enriched_lines + missing line_index on one + malformed vocab line_index
                enriched = []
                for idx in reversed(range(len(lines))):
                    item = {
                        "target_text": lines[idx]["target_text"],
                        "phonetic_text": "",
                        "translated_text": f"Translated-{idx}",
                    }
                    if idx != 0:
                        item["line_index"] = idx
                    enriched.append(item)
                return {
                    "ai_mode": "gemini",
                    "ai_error": None,
                    "lines": enriched,
                    "vocab": [
                        {
                            "word": "Dutch",
                            "phonetic": "",
                            "translation": "Nederlands",
                            "part_of_speech": "noun",
                            "cefr_level": cefr_level,
                            "line_index": "not-an-integer",
                            "distractors": ["French", "German", "Spanish"],
                        },
                        {
                            "word": "learning",
                            "phonetic": "",
                            "translation": "leren",
                            "part_of_speech": "verb",
                            "cefr_level": cefr_level,
                            "line_index": None,
                            "distractors": ["sleeping", "running", "cooking"],
                        },
                    ],
                }
            return {
                "ai_mode": "fallback",
                "ai_error": "Gemini HTTP 429: Resource exhausted",
                "lines": [
                    {
                        "line_index": idx,
                        "target_text": ln["target_text"],
                        "phonetic_text": "",
                        "translated_text": f"[Fallback] {ln['target_text']}",
                    }
                    for idx, ln in enumerate(lines)
                ],
                "vocab": [],
            }

        fake_meta = {
            "title": "Test Video",
            "channel_name": "Test Channel",
            "thumbnail_url": "/static/thumbs/amsterdam_cycling.jpg",
            "captions": [],
            "caption_source": "none",
        }
        req = app_main.VideoIngestRequest(
            youtube_url="https://youtu.be/test1234567",
            target_lang="nl",
            transcript_text="\n".join(transcript_lines),
            gemini_api_key="dummy-key",
        )
        with mock.patch("app.main.fetch_youtube_metadata_and_captions", return_value=fake_meta):
            with mock.patch("app.main.enrich_segment_with_gemini", side_effect=fake_enrich):
                res = app_main.ingest_video(req)

        self.assertEqual(res["ai_mode"], "fallback")
        self.assertIn("Partial Gemini failure", res["ai_error"])
        self.assertIn("Gemini HTTP 429", res["ai_error"])

        vid = app_main.get_video(res["video_id"])
        seg1_lines = vid["segments"][0]["lines"]
        self.assertEqual(seg1_lines[1]["translated_text"], "Translated-1")
        self.assertEqual(seg1_lines[2]["translated_text"], "Translated-2")
        self.assertEqual(len(vid["segments"][0]["vocab"]), 2)


class _FakeBytesResponse:
    def __init__(self, raw: bytes | str) -> None:
        self._raw = raw.encode("utf-8") if isinstance(raw, str) else raw

    def read(self) -> bytes:
        return self._raw

    def __enter__(self) -> "_FakeBytesResponse":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        return None


class YouTubeTranscriptUnitTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp_db = Path(tempfile.gettempdir()) / f"lingoloop_yt_unit_{os.getpid()}.db"
        if self._tmp_db.exists():
            self._tmp_db.unlink()
        self._orig_db_path = app_db.DB_PATH
        self._orig_env_path = app_services.ENV_FILE_PATH
        app_db.DB_PATH = self._tmp_db
        app_services.ENV_FILE_PATH = "/tmp/nonexistent_lingoloop_test.env"
        app_db.init_db()

    def tearDown(self) -> None:
        app_db.DB_PATH = self._orig_db_path
        app_services.ENV_FILE_PATH = self._orig_env_path
        if self._tmp_db.exists():
            self._tmp_db.unlink()

    def test_watch_html_player_response_and_classic_xml(self) -> None:
        player_json = {
            "videoDetails": {
                "title": "Taipei Tea Walk",
                "author": "Formosa Channel",
                "thumbnail": {"thumbnails": [{"url": "https://i.ytimg.com/vi/abc12345678/maxresdefault.jpg"}]},
            },
            "captions": {
                "playerCaptionsTracklistRenderer": {
                    "captionTracks": [
                        {
                            "languageCode": "en",
                            "kind": "asr",
                            "name": {"simpleText": "English [auto]"},
                            "baseUrl": "https://www.youtube.com/api/timedtext?v=abc12345678&lang=en&kind=asr",
                        },
                        {
                            "languageCode": "zh-Hans",
                            "name": {"simpleText": "Chinese [CC]"},
                            "baseUrl": "https://www.youtube.com/api/timedtext?v=abc12345678&lang=zh-Hans",
                        },
                    ]
                }
            },
        }
        watch_html = f"<html><script>var ytInitialPlayerResponse = {json.dumps(player_json)};</script></html>"
        xml_payload = (
            '<?xml version="1.0" encoding="utf-8"?>'
            "<transcript>"
            '<text start="0.5" dur="3.2">你好，歡迎來到台北。</text>'
            '<text start="4.0" dur="2.5">今天喝一杯烏龍茶 &amp; 咖啡。</text>'
            "</transcript>"
        )

        def fake_urlopen(req, timeout=6):
            url = req.full_url if hasattr(req, "full_url") else str(req)
            if "oembed" in url:
                raise urllib.error.URLError("oembed blocked")
            if "watch?v=" in url:
                return _FakeBytesResponse(watch_html)
            if "timedtext" in url and "lang=zh-Hans" in url:
                return _FakeBytesResponse(xml_payload)
            raise AssertionError(f"Unexpected URL: {url}")

        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
            res = app_services.fetch_youtube_metadata_and_captions("abc12345678", "zh-Hans")

        self.assertEqual(res["title"], "Taipei Tea Walk")
        self.assertEqual(res["channel_name"], "Formosa Channel")
        self.assertEqual(res["caption_source"], "youtube_captions")
        self.assertEqual(res["detected_lang"], "zh-Hans")
        self.assertEqual(res["caption_lang"], "zh-Hans")
        self.assertEqual(len(res["captions"]), 2)
        self.assertEqual(res["captions"][0]["start_sec"], 0.5)
        self.assertEqual(res["captions"][0]["end_sec"], 3.7)
        self.assertEqual(res["captions"][1]["target_text"], "今天喝一杯烏龍茶 & 咖啡。")

    def test_innertube_fallback_and_json3_parsing(self) -> None:
        consent_html = "<html><title>Before you continue to YouTube</title></html>"
        innertube_calls: list[str] = []
        json3_payload = {
            "events": [
                {"tStartMs": 1200, "dDurationMs": 2800, "segs": [{"utf8": "Goedemorgen "}, {"utf8": "allemaal."}]},
                {"tStartMs": 4200, "dDurationMs": 500, "segs": [{"utf8": "\n"}]},
                {"tStartMs": 5000, "dDurationMs": 3100, "segs": [{"utf8": "Welkom in Amsterdam!"}]},
            ]
        }

        def fake_urlopen(req, timeout=6):
            url = req.full_url if hasattr(req, "full_url") else str(req)
            if "oembed" in url:
                return _FakeBytesResponse(json.dumps({"title": "Amsterdam Morning", "author_name": "NL Daily"}))
            if "watch?v=" in url:
                return _FakeBytesResponse(consent_html)
            if "/youtubei/v1/player" in url:
                body = json.loads(req.data.decode("utf-8"))
                client_name = body["context"]["client"]["clientName"]
                innertube_calls.append(client_name)
                if client_name == "ANDROID":
                    raise urllib.error.URLError("android blocked")
                if client_name == "IOS":
                    return _FakeBytesResponse(
                        json.dumps(
                            {
                                "captions": {
                                    "playerCaptionsTracklistRenderer": {
                                        "captionTracks": [
                                            {
                                                "languageCode": "nl",
                                                "kind": "asr",
                                                "baseUrl": "https://www.youtube.com/api/timedtext?v=nlvid123456&lang=nl&kind=asr",
                                            }
                                        ]
                                    }
                                }
                            }
                        )
                    )
            if "timedtext" in url and "fmt=json3" in url:
                return _FakeBytesResponse(json.dumps(json3_payload))
            if "timedtext" in url:
                # First request without fmt=json3 returns empty, triggering fmt=json3 retry
                return _FakeBytesResponse(b"")
            raise AssertionError(f"Unexpected URL: {url}")

        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
            res = app_services.fetch_youtube_metadata_and_captions("nlvid123456", "nl")

        self.assertEqual(innertube_calls, ["ANDROID", "IOS"])
        self.assertEqual(res["caption_source"], "youtube_asr")
        self.assertEqual(res["detected_lang"], "nl")
        self.assertEqual(res["caption_lang"], "nl")
        self.assertEqual(len(res["captions"]), 2)
        self.assertEqual(res["captions"][0], {"start_sec": 1.2, "end_sec": 4.0, "target_text": "Goedemorgen allemaal."})
        self.assertEqual(res["captions"][1], {"start_sec": 5.0, "end_sec": 8.1, "target_text": "Welkom in Amsterdam!"})

    def test_timedtext_list_fallback_and_srv3_xml(self) -> None:
        track_list_xml = (
            '<?xml version="1.0" encoding="utf-8" ?>'
            "<transcript_list>"
            '<track id="0" name="" lang_code="en" lang_original="English"/>'
            '<track id="1" name="" lang_code="zh" lang_original="Chinese"/>'
            "</transcript_list>"
        )
        srv3_xml = (
            '<?xml version="1.0" encoding="utf-8" ?>'
            "<timedtext format=\"3\"><body>"
            '<p t="2500" d="3200"><s>今天</s><s>天气</s><s>真好。</s></p>'
            '<p t="6100" d="1000">我们去散步吧！</p>'
            "</body></timedtext>"
        )

        def fake_urlopen(req, timeout=6):
            url = req.full_url if hasattr(req, "full_url") else str(req)
            if "oembed" in url or "watch?v=" in url or "/youtubei/v1/player" in url:
                raise urllib.error.URLError("blocked")
            if "type=list" in url:
                return _FakeBytesResponse(track_list_xml)
            if "lang=zh" in url:
                return _FakeBytesResponse(srv3_xml)
            raise AssertionError(f"Unexpected URL: {url}")

        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
            # preferred_lang zh-Hans should pick base language match 'zh' over 'en'
            res = app_services.fetch_youtube_metadata_and_captions("zhvid123456", "zh-Hans")

        self.assertEqual(res["caption_source"], "youtube_captions")
        self.assertEqual(res["detected_lang"], "zh-Hans")
        self.assertEqual(res["caption_lang"], "zh")
        self.assertEqual(len(res["captions"]), 2)
        self.assertEqual(res["captions"][0], {"start_sec": 2.5, "end_sec": 5.7, "target_text": "今天天气真好。"})
        self.assertEqual(res["captions"][1], {"start_sec": 6.1, "end_sec": 7.6, "target_text": "我们去散步吧！"})

    def test_smart_track_selection_and_ingest_surfacing(self) -> None:
        # 1. Exact manual beats exact ASR
        chosen1 = app_services.select_caption_track(
            [
                {"languageCode": "en", "kind": "asr", "baseUrl": "https://example.com/asr"},
                {"languageCode": "en", "baseUrl": "https://example.com/manual"},
            ],
            "en",
        )
        self.assertEqual(chosen1["baseUrl"], "https://example.com/manual")

        # 2. Exact ASR beats unrelated manual
        chosen2 = app_services.select_caption_track(
            [
                {"languageCode": "fr", "baseUrl": "https://example.com/fr"},
                {"languageCode": "en", "kind": "asr", "baseUrl": "https://example.com/en-asr"},
            ],
            "en",
        )
        self.assertEqual(chosen2["baseUrl"], "https://example.com/en-asr")

        # 3. Base language match (zh for zh-Hant, nl-NL for nl)
        chosen3 = app_services.select_caption_track(
            [
                {"languageCode": "en", "baseUrl": "https://example.com/en"},
                {"languageCode": "zh", "baseUrl": "https://example.com/zh"},
            ],
            "zh-Hant",
        )
        self.assertEqual(chosen3["baseUrl"], "https://example.com/zh")

        # 4. Fallback to first available track (Spanish) when target is Dutch -> Gemini translates es -> nl
        fake_meta = {
            "title": "Madrid Tapas Tour",
            "channel_name": "Viaje TV",
            "thumbnail_url": "https://i.ytimg.com/vi/esvid123456/hqdefault.jpg",
            "captions": [{"start_sec": 0.0, "end_sec": 4.0, "target_text": "Hola amigos, hoy probamos tapas."}],
            "caption_source": "youtube_asr",
            "detected_lang": "es",
            "caption_lang": "es-419",
        }
        captured_enrich: dict = {}

        def fake_enrich(lines, native_lang, target_lang, cefr_level, api_key_override=None, source_lang=None):
            captured_enrich["source_lang"] = source_lang
            captured_enrich["target_lang"] = target_lang
            return {
                "ai_mode": "gemini",
                "ai_error": None,
                "lines": [
                    {
                        "line_index": 0,
                        "target_text": "Hallo vrienden, vandaag proeven we tapas.",
                        "phonetic_text": "",
                        "translated_text": "Hello friends, today we try tapas.",
                    }
                ],
                "vocab": [],
            }

        req = app_main.VideoIngestRequest(
            youtube_url="https://youtu.be/esvid123456",
            source_lang="target",
            target_lang="nl",
            gemini_api_key="dummy-key",
        )
        with mock.patch("app.main.fetch_youtube_metadata_and_captions", return_value=fake_meta):
            with mock.patch("app.main.enrich_segment_with_gemini", side_effect=fake_enrich):
                ingest_res = app_main.ingest_video(req)

        self.assertEqual(captured_enrich["source_lang"], "es")
        self.assertEqual(captured_enrich["target_lang"], "nl")
        self.assertEqual(ingest_res["caption_source"], "youtube_asr")
        self.assertEqual(ingest_res["caption_lang"], "es-419")
        self.assertEqual(ingest_res["source_lang"], "es")

        vid = app_main.get_video(ingest_res["video_id"])
        self.assertEqual(vid["video"]["caption_source"], "youtube_asr")
        self.assertEqual(vid["video"]["caption_lang"], "es-419")
        self.assertEqual(vid["segments"][0]["lines"][0]["target_text"], "Hallo vrienden, vandaag proeven we tapas.")

    def test_parse_youtube_sidebar_two_line_transcript(self) -> None:
        raw = "0:00\nHello everyone\n0:05\nWelcome back to the channel"
        parsed = app_services.parse_transcript_text(raw)
        self.assertEqual(len(parsed), 2)
        self.assertEqual(parsed[0]["start_sec"], 0.0)
        self.assertEqual(parsed[0]["end_sec"], 5.0)
        self.assertEqual(parsed[0]["target_text"], "Hello everyone")
        self.assertEqual(parsed[1]["start_sec"], 5.0)
        self.assertEqual(parsed[1]["target_text"], "Welcome back to the channel")


AUTH_TEST_DB = os.path.join(tempfile.gettempdir(), "lingoloop_auth_test.db")
AUTH_TEST_PORT = 18100
AUTH_BASE_URL = f"http://127.0.0.1:{AUTH_TEST_PORT}"


def auth_req(
    method: str,
    path: str,
    body: dict | None = None,
    token: str | None = None,
    cookie: str | None = None,
) -> tuple[int, dict, dict[str, str]]:
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers: dict[str, str] = {}
    if body is not None:
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if cookie:
        headers["Cookie"] = cookie
    req = urllib.request.Request(f"{AUTH_BASE_URL}{path}", data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            resp_headers = {k.lower(): v for k, v in resp.headers.items()}
            return resp.status, json.loads(resp.read().decode("utf-8")), resp_headers
    except urllib.error.HTTPError as e:
        resp_headers = {k.lower(): v for k, v in e.headers.items()}
        return e.code, json.loads(e.read().decode("utf-8")), resp_headers


class AuthAndUserProgressTests(unittest.TestCase):
    proc: subprocess.Popen | None = None

    @classmethod
    def setUpClass(cls) -> None:
        if os.path.exists(AUTH_TEST_DB):
            os.remove(AUTH_TEST_DB)
        env = os.environ.copy()
        env["LINGOLOOP_DB_PATH"] = AUTH_TEST_DB
        env["LINGOLOOP_ENV_FILE"] = "/tmp/nonexistent_lingoloop_test.env"
        env.pop("GEMINI_API_KEY", None)
        cls.proc = subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(AUTH_TEST_PORT)],
            cwd="/home/antigravity/lingoloop",
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        for _ in range(30):
            try:
                code, _, _ = auth_req("GET", "/api/health")
                if code == 200:
                    return
            except Exception:
                time.sleep(0.2)
        raise RuntimeError("Auth test server failed to start")

    @classmethod
    def tearDownClass(cls) -> None:
        if cls.proc:
            cls.proc.terminate()
            cls.proc.wait(timeout=5)
        if os.path.exists(AUTH_TEST_DB):
            os.remove(AUTH_TEST_DB)

    def test_01_me_before_and_after_test_account_login(self) -> None:
        # Unauthenticated /api/auth/me
        code, me_guest, _ = auth_req("GET", "/api/auth/me")
        self.assertEqual(code, 200)
        self.assertFalse(me_guest["authenticated"])
        self.assertIsNone(me_guest["user"])
        self.assertEqual(me_guest["test_account"]["email"], "test@lingoloop.app")
        self.assertEqual(me_guest["test_account"]["password_hint"], "lingoloop123")
        self.assertEqual(me_guest["test_account"]["display_name"], "Alex (Test Learner)")

        # Login with seeded test account (also verifying trim + lowercase)
        code, login_res, headers = auth_req(
            "POST",
            "/api/auth/login",
            {"email": "  TEST@LingoLoop.app ", "password": "lingoloop123"},
        )
        self.assertEqual(code, 200)
        token = login_res["token"]
        self.assertTrue(token)
        self.assertEqual(login_res["user"]["id"], "test-learner")
        self.assertEqual(login_res["user"]["email"], "test@lingoloop.app")
        self.assertEqual(login_res["user"]["display_name"], "Alex (Test Learner)")
        self.assertTrue(login_res["profile"]["onboarding_completed"])
        self.assertIn("lingoloop_session=", headers.get("set-cookie", ""))

        # /api/auth/me with Bearer token
        code, me_auth, _ = auth_req("GET", "/api/auth/me", token=token)
        self.assertEqual(code, 200)
        self.assertTrue(me_auth["authenticated"])
        self.assertEqual(me_auth["user"]["id"], "test-learner")
        self.assertGreaterEqual(me_auth["stats"]["segments_started"], 1)
        self.assertGreaterEqual(me_auth["stats"]["words_mastered"], 1)

        # /api/auth/me with Cookie auth
        code, me_cookie, _ = auth_req("GET", "/api/auth/me", cookie=f"lingoloop_session={token}")
        self.assertEqual(code, 200)
        self.assertTrue(me_cookie["authenticated"])
        self.assertEqual(me_cookie["user"]["id"], "test-learner")

        # Seeded progress on taipei-coffee-seg-1 is visible for test-learner
        code, vid, _ = auth_req("GET", "/api/videos/taipei-coffee", token=token)
        self.assertEqual(code, 200)
        seg = vid["segments"][0]
        self.assertEqual(seg["watch1_pct"], 100.0)
        self.assertEqual(seg["watch2_pct"], 60.0)
        self.assertTrue(seg["watch2_unlocked"])
        self.assertFalse(seg["watch3_unlocked"])

    def test_02_register_validation_duplicate_and_invalid_login(self) -> None:
        # Invalid email
        code, _, _ = auth_req(
            "POST",
            "/api/auth/register",
            {"email": "not-an-email", "password": "password123", "display_name": "Bad"},
        )
        self.assertEqual(code, 400)

        # Short password
        code, _, _ = auth_req(
            "POST",
            "/api/auth/register",
            {"email": "short@example.com", "password": "123", "display_name": "Short"},
        )
        self.assertEqual(code, 400)

        # Valid registration
        code, reg, headers = auth_req(
            "POST",
            "/api/auth/register",
            {"email": "  Alice@Example.COM ", "password": "secret123", "display_name": "Alice"},
        )
        self.assertEqual(code, 200)
        self.assertEqual(reg["user"]["email"], "alice@example.com")
        self.assertEqual(reg["user"]["display_name"], "Alice")
        self.assertTrue(reg["token"])
        self.assertIn("lingoloop_session=", headers.get("set-cookie", ""))

        # Duplicate email -> 409
        code, _, _ = auth_req(
            "POST",
            "/api/auth/register",
            {"email": "alice@example.com", "password": "otherpassword", "display_name": "Alice 2"},
        )
        self.assertEqual(code, 409)

        # Wrong password -> 401
        code, _, _ = auth_req(
            "POST",
            "/api/auth/login",
            {"email": "alice@example.com", "password": "wrongpassword"},
        )
        self.assertEqual(code, 401)

        # Unknown email -> 401
        code, _, _ = auth_req(
            "POST",
            "/api/auth/login",
            {"email": "nobody@example.com", "password": "password123"},
        )
        self.assertEqual(code, 401)

    def test_03_user_isolation_and_persistence_across_logout_relogin(self) -> None:
        # Register User A and User B
        code, reg_a, _ = auth_req(
            "POST",
            "/api/auth/register",
            {"email": "usera@example.com", "password": "passwordA1", "display_name": "User A"},
        )
        self.assertEqual(code, 200)
        token_a = reg_a["token"]

        code, reg_b, _ = auth_req(
            "POST",
            "/api/auth/register",
            {"email": "userb@example.com", "password": "passwordB1", "display_name": "User B"},
        )
        self.assertEqual(code, 200)
        token_b = reg_b["token"]

        # User A updates profile preferences
        code, prof_a, _ = auth_req(
            "PUT",
            "/api/profile",
            {
                "native_lang": "en",
                "target_lang": "nl",
                "cefr_level": "A2",
                "interests": ["tech"],
                "onboarding_completed": True,
            },
            token=token_a,
        )
        self.assertEqual(code, 200)
        self.assertEqual(prof_a["profile"]["target_lang"], "nl")
        self.assertEqual(prof_a["profile"]["cefr_level"], "A2")

        # User A completes all 3 watches + all 3 practice sessions on taipei-coffee-seg-1
        seg_id = "taipei-coffee-seg-1"
        for stage in (1, 2, 3):
            code, _res, _ = auth_req(
                "POST",
                f"/api/segments/{seg_id}/progress",
                {"stage": stage, "buckets": list(range(0, 72))},
                token=token_a,
            )
            self.assertEqual(code, 200)
        for sess in (1, 2, 3):
            code, _res, _ = auth_req(
                "POST",
                f"/api/exercises/{seg_id}/submit",
                {"session": sess, "score": 6, "total": 6},
                token=token_a,
            )
            self.assertEqual(code, 200)

        # User A reviews a vocab item
        vocab_id = "taipei-coffee-seg-1-w-1"
        code, rev_a, _ = auth_req(
            "POST",
            f"/api/vocab/{vocab_id}/review",
            {"quality": 5},
            token=token_a,
        )
        self.assertEqual(code, 200)
        self.assertGreaterEqual(rev_a["item"]["mastery_level"], 2)

        # User A ingests a private custom video
        code, ing_a, _ = auth_req(
            "POST",
            "/api/videos/ingest",
            {
                "youtube_url": "https://youtu.be/dQw4w9WgXcQ",
                "target_lang": "nl",
                "category": "tech",
                "transcript_text": "[0:00] Hallo wereld in Nederland.\n[0:05] Dit is een privé les.",
            },
            token=token_a,
        )
        self.assertEqual(code, 200)
        user_a_video_id = ing_a["video_id"]

        # Verify User B is completely isolated from User A
        code, prof_b, _ = auth_req("GET", "/api/profile", token=token_b)
        self.assertEqual(code, 200)
        self.assertEqual(prof_b["profile"]["target_lang"], "zh-Hans")
        self.assertEqual(prof_b["profile"]["cefr_level"], "B1")
        self.assertFalse(prof_b["profile"]["onboarding_completed"])

        code, vid_b, _ = auth_req("GET", "/api/videos/taipei-coffee", token=token_b)
        self.assertEqual(code, 200)
        self.assertEqual(vid_b["segments"][0]["watch1_pct"], 0.0)
        self.assertEqual(vid_b["segments"][0]["session3_done"], 0)

        code, vocab_b, _ = auth_req("GET", "/api/vocab", token=token_b)
        self.assertEqual(code, 200)
        w1_b = next(i for i in vocab_b["items"] if i["id"] == vocab_id)
        self.assertEqual(w1_b["mastery_level"], 0)

        code, disc_b, _ = auth_req("GET", "/api/discover", token=token_b)
        self.assertEqual(code, 200)
        self.assertNotIn(user_a_video_id, [v["id"] for v in disc_b["videos"]])

        code, _, _ = auth_req("GET", f"/api/videos/{user_a_video_id}", token=token_b)
        self.assertEqual(code, 404)

        # User A logs out -> old token is invalidated
        code, out, _ = auth_req("POST", "/api/auth/logout", token=token_a)
        self.assertEqual(code, 200)
        self.assertTrue(out["ok"])

        code, me_after_logout, _ = auth_req("GET", "/api/auth/me", token=token_a)
        self.assertEqual(code, 200)
        self.assertFalse(me_after_logout["authenticated"])

        # User A logs back in -> all preferences, progress, vocab, and videos persist
        code, relogin_a, _ = auth_req(
            "POST",
            "/api/auth/login",
            {"email": "usera@example.com", "password": "passwordA1"},
        )
        self.assertEqual(code, 200)
        new_token_a = relogin_a["token"]
        self.assertNotEqual(new_token_a, token_a)
        self.assertEqual(relogin_a["profile"]["target_lang"], "nl")
        self.assertEqual(relogin_a["profile"]["cefr_level"], "A2")
        self.assertTrue(relogin_a["profile"]["onboarding_completed"])

        code, me_a2, _ = auth_req("GET", "/api/auth/me", token=new_token_a)
        self.assertEqual(code, 200)
        self.assertTrue(me_a2["authenticated"])
        self.assertEqual(me_a2["stats"]["segments_started"], 1)
        self.assertEqual(me_a2["stats"]["segments_completed"], 1)
        self.assertGreaterEqual(me_a2["stats"]["words_mastered"], 6)

        code, vid_a2, _ = auth_req("GET", "/api/videos/taipei-coffee", token=new_token_a)
        self.assertEqual(code, 200)
        self.assertEqual(vid_a2["segments"][0]["session3_done"], 1)
        self.assertGreaterEqual(vid_a2["segments"][0]["watch3_pct"], 90.0)

        code, disc_a2, _ = auth_req("GET", "/api/discover", token=new_token_a)
        self.assertEqual(code, 200)
        self.assertIn(user_a_video_id, [v["id"] for v in disc_a2["videos"]])


if __name__ == "__main__":
    unittest.main()
