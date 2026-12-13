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


if __name__ == "__main__":
    unittest.main()
