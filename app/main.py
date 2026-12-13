import json
import os
import random
import re
import uuid
from pathlib import Path
from typing import Any

from fastapi import Body, FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.db import get_conn, init_db, utc_now_iso
from app.services import (
    DEMO_TRANSCRIPTS,
    compute_srs_next,
    enrich_segment_with_gemini,
    fetch_youtube_metadata_and_captions,
    parse_transcript_text,
    parse_youtube_id,
    segment_lines,
    test_gemini_connection,
)

STATIC_DIR = Path(__file__).resolve().parent / "static"

app = FastAPI(title="LingoLoop PWA API", version="1.0.0")
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.on_event("startup")
def on_startup() -> None:
    init_db()


class ProfileUpdate(BaseModel):
    native_lang: str | None = None
    target_lang: str | None = None
    cefr_level: str | None = None
    chinese_script: str | None = None
    show_phonetics: bool | None = None
    interests: list[str] | None = None
    onboarding_completed: bool | None = None


class VideoIngestRequest(BaseModel):
    youtube_url: str
    source_lang: str | None = None  # "target" | "native" | "auto" | explicit lang code
    target_lang: str | None = None
    cefr_level: str | None = None
    category: str = "daily"
    transcript_text: str | None = None
    custom_start_sec: int | None = None
    custom_end_sec: int | None = None
    gemini_api_key: str | None = None
    force_refresh: bool = False


class GeminiTestRequest(BaseModel):
    gemini_api_key: str | None = None


class ProgressUpdateRequest(BaseModel):
    stage: int = Field(..., ge=1, le=3)
    current_sec: float | None = None
    buckets: list[int] | None = None


class ExerciseSubmitRequest(BaseModel):
    session: int = Field(..., ge=1, le=3)
    score: int = Field(..., ge=0)
    total: int = Field(..., ge=1)


class VocabReviewRequest(BaseModel):
    quality: int = Field(..., ge=0, le=5)


def _row_to_profile(row: Any) -> dict[str, Any]:
    return {
        "native_lang": row["native_lang"],
        "target_lang": row["target_lang"],
        "cefr_level": row["cefr_level"],
        "chinese_script": row["chinese_script"],
        "show_phonetics": bool(row["show_phonetics"]),
        "interests": json.loads(row["interests"] or "[]"),
        "onboarding_completed": bool(row["onboarding_completed"]),
        "updated_at": row["updated_at"],
    }


def _due_vocab_count(conn: Any) -> int:
    now = utc_now_iso()
    row = conn.execute(
        "SELECT COUNT(*) AS c FROM vocabulary_items WHERE next_review_at IS NOT NULL AND next_review_at <= ?",
        (now,),
    ).fetchone()
    return int(row["c"]) if row else 0


@app.get("/", response_class=HTMLResponse)
def serve_index() -> FileResponse:
    return FileResponse(str(STATIC_DIR / "index.html"))


@app.get("/manifest.json")
def serve_manifest() -> FileResponse:
    return FileResponse(str(STATIC_DIR / "manifest.json"), media_type="application/manifest+json")


@app.get("/sw.js")
def serve_sw() -> FileResponse:
    return FileResponse(str(STATIC_DIR / "sw.js"), media_type="application/javascript")


@app.get("/api/health")
def health() -> dict[str, Any]:
    from app.services import _resolve_gemini_api_key

    return {
        "status": "ok",
        "gemini_env_configured": bool(_resolve_gemini_api_key()),
    }


@app.post("/api/gemini/test")
def gemini_test(body: GeminiTestRequest | None = Body(default=None)) -> dict[str, Any]:
    key = body.gemini_api_key if body else None
    return test_gemini_connection(api_key_override=key)


@app.get("/api/profile")
def get_profile() -> dict[str, Any]:
    conn = get_conn()
    try:
        row = conn.execute("SELECT * FROM user_profile WHERE id = 1").fetchone()
        return {"profile": _row_to_profile(row), "due_count": _due_vocab_count(conn)}
    finally:
        conn.close()


@app.put("/api/profile")
def update_profile(body: ProfileUpdate) -> dict[str, Any]:
    conn = get_conn()
    try:
        row = conn.execute("SELECT * FROM user_profile WHERE id = 1").fetchone()
        current = _row_to_profile(row)
        native_lang = body.native_lang or current["native_lang"]
        target_lang = body.target_lang or current["target_lang"]
        cefr_level = body.cefr_level or current["cefr_level"]
        chinese_script = body.chinese_script or current["chinese_script"]
        show_phonetics = body.show_phonetics if body.show_phonetics is not None else current["show_phonetics"]
        interests = body.interests if body.interests is not None else current["interests"]
        onboarding_completed = (
            body.onboarding_completed if body.onboarding_completed is not None else current["onboarding_completed"]
        )

        if native_lang == target_lang:
            raise HTTPException(status_code=400, detail="Native language and target language must differ.")

        conn.execute(
            """
            UPDATE user_profile
            SET native_lang = ?, target_lang = ?, cefr_level = ?, chinese_script = ?,
                show_phonetics = ?, interests = ?, onboarding_completed = ?, updated_at = ?
            WHERE id = 1
            """,
            (
                native_lang,
                target_lang,
                cefr_level,
                chinese_script,
                1 if show_phonetics else 0,
                json.dumps(interests),
                1 if onboarding_completed else 0,
                utc_now_iso(),
            ),
        )
        conn.commit()
        updated = conn.execute("SELECT * FROM user_profile WHERE id = 1").fetchone()
        return {"profile": _row_to_profile(updated), "due_count": _due_vocab_count(conn)}
    finally:
        conn.close()


@app.get("/api/discover")
def discover_videos(
    category: str = Query(default="all"),
    target_lang: str | None = Query(default=None),
) -> dict[str, Any]:
    conn = get_conn()
    try:
        sql = """
            SELECT v.*,
              (SELECT COUNT(*) FROM video_segments s WHERE s.video_id = v.id) AS segment_count,
              (SELECT COUNT(*) FROM vocabulary_items w WHERE w.video_id = v.id) AS vocab_count,
              (SELECT MAX(watch1_pct) FROM video_segments s WHERE s.video_id = v.id) AS max_w1,
              (SELECT MAX(session3_done) FROM video_segments s WHERE s.video_id = v.id) AS completed_any
            FROM videos v
            WHERE 1=1
        """
        params: list[Any] = []
        if category and category != "all":
            sql += " AND v.category = ?"
            params.append(category)
        if target_lang and target_lang != "all":
            sql += " AND v.target_lang = ?"
            params.append(target_lang)
        sql += " ORDER BY v.is_starter ASC, v.created_at DESC"
        rows = conn.execute(sql, params).fetchall()
        videos = [dict(r) for r in rows]
        return {"videos": videos, "due_count": _due_vocab_count(conn)}
    finally:
        conn.close()


def _map_enriched_lines(enriched_lines: list[Any], num_orig: int) -> dict[int, dict[str, Any]]:
    mapped: dict[int, dict[str, Any]] = {}
    for pos, ln in enumerate(enriched_lines):
        if not isinstance(ln, dict):
            continue
        raw_li = ln.get("line_index")
        li: int | None = None
        if raw_li is not None and not isinstance(raw_li, bool):
            try:
                li = int(raw_li)
            except (TypeError, ValueError):
                li = None
        if li is None or li < 0 or li >= num_orig:
            li = pos if (pos < num_orig and pos not in mapped) else None
        if li is not None and li not in mapped:
            mapped[li] = ln
    return mapped


def _safe_line_index(raw_val: Any, num_orig: int) -> int:
    if num_orig <= 0:
        return 0
    try:
        if isinstance(raw_val, bool) or raw_val is None:
            idx = 0
        else:
            idx = int(raw_val)
    except (TypeError, ValueError):
        idx = 0
    return min(max(0, idx), num_orig - 1)


@app.post("/api/videos/ingest")
def ingest_video(body: VideoIngestRequest) -> dict[str, Any]:
    yt_id = parse_youtube_id(body.youtube_url)
    if not yt_id:
        raise HTTPException(status_code=400, detail="Invalid YouTube URL. Please paste a youtube.com/watch?v=... or youtu.be/... link.")

    conn = get_conn()
    try:
        prof = _row_to_profile(conn.execute("SELECT * FROM user_profile WHERE id = 1").fetchone())
        native_lang = prof["native_lang"]
        target_lang = body.target_lang or prof["target_lang"]
        cefr_level = body.cefr_level or prof["cefr_level"]

        raw_source = (body.source_lang or "").strip()
        if raw_source == "native":
            requested_source: str | None = native_lang
        elif raw_source in ("", "target"):
            requested_source = target_lang
        elif raw_source == "auto":
            requested_source = None
        else:
            requested_source = raw_source

        has_user_key = bool((body.gemini_api_key or "").strip())
        # Check if same YouTube ID + source_lang + target_lang already exists and no custom override / key / force_refresh
        if (
            requested_source is not None
            and not body.force_refresh
            and not has_user_key
            and not body.transcript_text
            and body.custom_start_sec is None
            and body.custom_end_sec is None
        ):
            existing = conn.execute(
                "SELECT id, source_lang FROM videos WHERE youtube_id = ? AND source_lang = ? AND target_lang = ? LIMIT 1",
                (yt_id, requested_source, target_lang),
            ).fetchone()
            if existing:
                return {
                    "video_id": existing["id"],
                    "reused": True,
                    "source_lang": existing["source_lang"],
                    "ai_mode": "cached",
                    "ai_error": None,
                    "caption_source": "cached",
                }

        meta = fetch_youtube_metadata_and_captions(yt_id, requested_source or target_lang)
        raw_lines: list[dict[str, Any]] = []
        caption_source = meta["caption_source"]
        effective_source = requested_source or (
            meta["detected_lang"] if meta["captions"] else target_lang
        )

        if body.transcript_text and body.transcript_text.strip():
            raw_lines = parse_transcript_text(body.transcript_text)
            caption_source = "user_transcript"
        elif meta["captions"]:
            raw_lines = meta["captions"]
        else:
            # Fallback demo lines with parallel target_text + translated_text so both scenarios work cleanly offline
            demo = DEMO_TRANSCRIPTS.get(target_lang, DEMO_TRANSCRIPTS["zh-Hans"])
            raw_lines = [
                {
                    "start_sec": s,
                    "end_sec": e,
                    "source_text": trans if effective_source != target_lang else tgt,
                    "target_text": tgt,
                    "phonetic_text": phon,
                    "translated_text": trans,
                }
                for (s, e, tgt, phon, trans) in demo
            ]
            caption_source = "demo_fallback"

        segs = segment_lines(
            raw_lines,
            custom_start=body.custom_start_sec,
            custom_end=body.custom_end_sec,
        )
        if not segs:
            raise HTTPException(status_code=400, detail="Could not parse any subtitle lines for this video.")

        total_duration = int(max(s["end_sec"] for s in segs))
        video_id = f"yt-{yt_id}-{uuid.uuid4().hex[:6]}"
        now = utc_now_iso()

        # Use one of our crisp local thumbnails if YouTube thumbnail is unreachable, or pass YouTube thumbnail
        thumb_url = meta["thumbnail_url"]

        conn.execute(
            """
            INSERT INTO videos (
                id, youtube_id, youtube_url, title, channel_name, thumbnail_url,
                source_lang, target_lang, cefr_level, category, duration_sec, is_starter, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
            """,
            (
                video_id,
                yt_id,
                f"https://www.youtube.com/watch?v={yt_id}",
                meta["title"],
                meta["channel_name"],
                thumb_url,
                effective_source,
                target_lang,
                cefr_level,
                body.category or "daily",
                total_duration,
                now,
            ),
        )

        seg_modes: list[str] = []
        seg_errors: list[str] = []
        for seg in segs:
            seg_id = f"{video_id}-seg-{seg['segment_index']}"
            conn.execute(
                """
                INSERT INTO video_segments (
                    id, video_id, segment_index, title, start_sec, end_sec, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (seg_id, video_id, seg["segment_index"], seg["title"], seg["start_sec"], seg["end_sec"], now),
            )
            enriched = enrich_segment_with_gemini(
                seg["lines"],
                native_lang=native_lang,
                target_lang=target_lang,
                cefr_level=cefr_level,
                api_key_override=body.gemini_api_key,
                source_lang=effective_source,
            )
            seg_modes.append(enriched.get("ai_mode", "fallback"))
            if enriched.get("ai_error"):
                seg_errors.append(str(enriched["ai_error"]))

            enriched_lines = enriched.get("lines") or []
            enriched_by_idx = _map_enriched_lines(enriched_lines, len(seg["lines"]))

            for idx, orig in enumerate(seg["lines"]):
                ln = enriched_by_idx.get(idx) or {}
                conn.execute(
                    """
                    INSERT INTO subtitle_lines (
                        segment_id, line_index, start_sec, end_sec, target_text, phonetic_text, translated_text
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        seg_id,
                        idx,
                        orig["start_sec"],
                        orig["end_sec"],
                        ln.get("target_text") or orig["target_text"],
                        ln.get("phonetic_text") or orig.get("phonetic_text", ""),
                        ln.get("translated_text") or orig.get("translated_text", ""),
                    ),
                )

            for v_idx, v in enumerate(enriched.get("vocab") or []):
                if not isinstance(v, dict):
                    continue
                line_idx = _safe_line_index(v.get("line_index", 0), len(seg["lines"]))
                orig_line = seg["lines"][line_idx]
                el = enriched_by_idx.get(line_idx) or orig_line
                distractors = v.get("distractors") if isinstance(v.get("distractors"), list) else []
                conn.execute(
                    """
                    INSERT INTO vocabulary_items (
                        id, segment_id, video_id, target_lang, word, phonetic, translation,
                        part_of_speech, cefr_level, context_sentence, context_phonetic,
                        context_translation, clip_start_sec, clip_end_sec, distractors, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        f"{seg_id}-w-{v_idx+1}",
                        seg_id,
                        video_id,
                        target_lang,
                        v.get("word", ""),
                        v.get("phonetic", ""),
                        v.get("translation", ""),
                        v.get("part_of_speech", "noun"),
                        v.get("cefr_level", cefr_level),
                        el.get("target_text") or orig_line["target_text"],
                        el.get("phonetic_text") or orig_line.get("phonetic_text", ""),
                        el.get("translated_text") or orig_line.get("translated_text", ""),
                        orig_line["start_sec"],
                        orig_line["end_sec"],
                        json.dumps([str(d) for d in distractors]),
                        now,
                    ),
                )

        if seg_modes and all(m == "gemini" for m in seg_modes):
            ai_mode_used = "gemini"
            ai_error_out: str | None = None
        else:
            ai_mode_used = "fallback"
            unique_errors = list(dict.fromkeys(e for e in seg_errors if e))
            if not unique_errors:
                ai_error_out = None
            elif "gemini" in seg_modes:
                fail_cnt = sum(1 for m in seg_modes if m != "gemini")
                ai_error_out = f"Partial Gemini failure ({fail_cnt}/{len(seg_modes)} segments fell back): {unique_errors[0]}"
            else:
                ai_error_out = unique_errors[0] if len(unique_errors) == 1 else " | ".join(unique_errors)

        conn.commit()
        return {
            "video_id": video_id,
            "reused": False,
            "source_lang": effective_source,
            "target_lang": target_lang,
            "ai_mode": ai_mode_used,
            "ai_error": ai_error_out,
            "caption_source": caption_source,
            "segment_count": len(segs),
        }
    finally:
        conn.close()


def _serialize_segment(conn: Any, seg_row: Any) -> dict[str, Any]:
    seg = dict(seg_row)
    seg_id = seg["id"]
    lines = [
        dict(r)
        for r in conn.execute(
            "SELECT * FROM subtitle_lines WHERE segment_id = ? ORDER BY line_index ASC",
            (seg_id,),
        ).fetchall()
    ]
    vocab = []
    for vr in conn.execute(
        "SELECT * FROM vocabulary_items WHERE segment_id = ? ORDER BY id ASC",
        (seg_id,),
    ).fetchall():
        vd = dict(vr)
        vd["distractors"] = json.loads(vd.get("distractors") or "[]")
        vocab.append(vd)

    seg["watch1_unlocked"] = True
    seg["watch2_unlocked"] = float(seg["watch1_pct"]) >= 90.0
    seg["watch3_unlocked"] = float(seg["watch2_pct"]) >= 90.0
    seg["practice_unlocked"] = float(seg["watch3_pct"]) >= 90.0
    seg["lines"] = lines
    seg["vocab"] = vocab
    return seg


@app.get("/api/videos/{video_id}")
def get_video(video_id: str) -> dict[str, Any]:
    conn = get_conn()
    try:
        v_row = conn.execute("SELECT * FROM videos WHERE id = ?", (video_id,)).fetchone()
        if not v_row:
            raise HTTPException(status_code=404, detail="Video lesson not found.")
        seg_rows = conn.execute(
            "SELECT * FROM video_segments WHERE video_id = ? ORDER BY segment_index ASC",
            (video_id,),
        ).fetchall()
        segments = [_serialize_segment(conn, sr) for sr in seg_rows]
        return {"video": dict(v_row), "segments": segments}
    finally:
        conn.close()


@app.post("/api/segments/{segment_id}/progress")
def update_segment_progress(segment_id: str, body: ProgressUpdateRequest) -> dict[str, Any]:
    conn = get_conn()
    try:
        seg = conn.execute("SELECT * FROM video_segments WHERE id = ?", (segment_id,)).fetchone()
        if not seg:
            raise HTTPException(status_code=404, detail="Segment not found.")

        stage = body.stage
        if stage == 2 and float(seg["watch1_pct"]) < 90.0:
            raise HTTPException(status_code=403, detail="Watch 2 is locked until Watch 1 reaches 90%.")
        if stage == 3 and float(seg["watch2_pct"]) < 90.0:
            raise HTTPException(status_code=403, detail="Watch 3 is locked until Watch 2 reaches 90%.")

        start_sec = int(seg["start_sec"])
        end_sec = int(seg["end_sec"])
        total_secs = max(1, end_sec - start_sec)

        col_pct = f"watch{stage}_pct"
        col_buckets = f"watch{stage}_buckets"
        existing_buckets = set(json.loads(seg[col_buckets] or "[]"))

        if body.buckets:
            for b in body.buckets:
                if start_sec <= b < end_sec:
                    existing_buckets.add(int(b))
        if body.current_sec is not None:
            sec_i = int(body.current_sec)
            if start_sec <= sec_i <= end_sec:
                # Count current second and immediate previous bucket to handle timer intervals smoothly
                for b in (sec_i - 1, sec_i):
                    if start_sec <= b < end_sec:
                        existing_buckets.add(b)

        pct = min(100.0, round((len(existing_buckets) / total_secs) * 100.0, 1))
        pct = max(pct, float(seg[col_pct]))

        conn.execute(
            f"UPDATE video_segments SET {col_pct} = ?, {col_buckets} = ?, updated_at = ? WHERE id = ?",
            (pct, json.dumps(sorted(existing_buckets)), utc_now_iso(), segment_id),
        )
        conn.commit()
        updated = conn.execute("SELECT * FROM video_segments WHERE id = ?", (segment_id,)).fetchone()
        return {"segment": _serialize_segment(conn, updated)}
    finally:
        conn.close()


@app.get("/api/exercises/{segment_id}")
def get_exercises(segment_id: str) -> dict[str, Any]:
    conn = get_conn()
    try:
        seg = conn.execute("SELECT * FROM video_segments WHERE id = ?", (segment_id,)).fetchone()
        if not seg:
            raise HTTPException(status_code=404, detail="Segment not found.")
        if float(seg["watch3_pct"]) < 90.0:
            raise HTTPException(status_code=403, detail="Exercises unlock after Watch 3 reaches 90%.")

        vocab_rows = conn.execute(
            "SELECT * FROM vocabulary_items WHERE segment_id = ? ORDER BY id ASC",
            (segment_id,),
        ).fetchall()
        vocab = [dict(r) for r in vocab_rows]
        if not vocab:
            raise HTTPException(status_code=404, detail="No vocabulary items found for this segment.")

        all_translations = [v["translation"] for v in vocab]
        all_words = [v["word"] for v in vocab]

        session1 = []
        session2 = []
        session3 = []

        for idx, v in enumerate(vocab):
            distractors = json.loads(v.get("distractors") or "[]")
            # Session 1: Meaning & Context Match
            choices_1 = [v["translation"]]
            for d in distractors:
                if d not in choices_1 and len(choices_1) < 4:
                    choices_1.append(d)
            for other in all_translations:
                if other not in choices_1 and len(choices_1) < 4:
                    choices_1.append(other)
            rng = random.Random(f"s1-{v['id']}")
            rng.shuffle(choices_1)
            session1.append(
                {
                    "id": f"s1-{v['id']}",
                    "vocab_id": v["id"],
                    "word": v["word"],
                    "phonetic": v["phonetic"],
                    "part_of_speech": v["part_of_speech"],
                    "cefr_level": v["cefr_level"],
                    "context_sentence": v["context_sentence"],
                    "context_translation": v["context_translation"],
                    "choices": choices_1,
                    "correct_answer": v["translation"],
                }
            )

            # Session 2: Audio Listening & Cloze
            sentence = v["context_sentence"]
            word = v["word"]
            if word in sentence:
                blanked = sentence.replace(word, "______", 1)
            else:
                # Case-insensitive fallback
                blanked = re.sub(re.escape(word), "______", sentence, count=1, flags=re.IGNORECASE)
                if blanked == sentence:
                    blanked = f"{sentence} (______)"
            choices_2 = [word]
            for ow in all_words:
                if ow not in choices_2 and len(choices_2) < 4:
                    choices_2.append(ow)
            rng2 = random.Random(f"s2-{v['id']}")
            rng2.shuffle(choices_2)
            session2.append(
                {
                    "id": f"s2-{v['id']}",
                    "vocab_id": v["id"],
                    "target_lang": v["target_lang"],
                    "clip_start_sec": v["clip_start_sec"],
                    "clip_end_sec": v["clip_end_sec"],
                    "full_sentence": sentence,
                    "blanked_sentence": blanked,
                    "context_phonetic": v["context_phonetic"],
                    "context_translation": v["context_translation"],
                    "choices": choices_2,
                    "correct_answer": word,
                }
            )

            # Session 3: Active Recall & Production
            session3.append(
                {
                    "id": f"s3-{v['id']}",
                    "vocab_id": v["id"],
                    "target_lang": v["target_lang"],
                    "prompt_translation": v["translation"],
                    "part_of_speech": v["part_of_speech"],
                    "phonetic_hint": v["phonetic"],
                    "context_translation": v["context_translation"],
                    "blanked_sentence": blanked,
                    "accepted_answers": [a for a in {v["word"], v["phonetic"]} if a],
                    "correct_answer": v["word"],
                }
            )

        return {
            "segment": _serialize_segment(conn, seg),
            "sessions": {
                "1": {"title": "Session 1 · Meaning & Context Match", "questions": session1},
                "2": {"title": "Session 2 · Audio Listening & Cloze", "questions": session2},
                "3": {"title": "Session 3 · Active Recall & Production", "questions": session3},
            },
        }
    finally:
        conn.close()


@app.post("/api/exercises/{segment_id}/submit")
def submit_exercise(segment_id: str, body: ExerciseSubmitRequest) -> dict[str, Any]:
    conn = get_conn()
    try:
        seg = conn.execute("SELECT * FROM video_segments WHERE id = ?", (segment_id,)).fetchone()
        if not seg:
            raise HTTPException(status_code=404, detail="Segment not found.")
        if float(seg["watch3_pct"]) < 90.0:
            raise HTTPException(status_code=403, detail="Exercises unlock after Watch 3 reaches 90%.")
        if body.session == 2 and not seg["session1_done"]:
            raise HTTPException(status_code=403, detail="Complete Session 1 before Session 2.")
        if body.session == 3 and not seg["session2_done"]:
            raise HTTPException(status_code=403, detail="Complete Session 2 before Session 3.")

        pct_score = round((body.score / body.total) * 100)
        done_col = f"session{body.session}_done"
        score_col = f"session{body.session}_score"
        conn.execute(
            f"UPDATE video_segments SET {done_col} = 1, {score_col} = ?, updated_at = ? WHERE id = ?",
            (pct_score, utc_now_iso(), segment_id),
        )

        # Upon completing Session 3, graduate segment vocabulary into the SRS review queue
        if body.session == 3:
            vocab_rows = conn.execute(
                "SELECT * FROM vocabulary_items WHERE segment_id = ?", (segment_id,)
            ).fetchall()
            for vr in vocab_rows:
                if vr["next_review_at"] is None:
                    srs = compute_srs_next(float(vr["ease_factor"]), int(vr["interval_days"]), int(vr["repetitions"]), 4)
                    conn.execute(
                        """
                        UPDATE vocabulary_items
                        SET ease_factor = ?, interval_days = ?, repetitions = ?, mastery_level = ?, next_review_at = ?
                        WHERE id = ?
                        """,
                        (
                            srs["ease_factor"],
                            srs["interval_days"],
                            srs["repetitions"],
                            srs["mastery_level"],
                            srs["next_review_at"],
                            vr["id"],
                        ),
                    )

        conn.commit()
        updated = conn.execute("SELECT * FROM video_segments WHERE id = ?", (segment_id,)).fetchone()
        return {"segment": _serialize_segment(conn, updated), "due_count": _due_vocab_count(conn)}
    finally:
        conn.close()


@app.get("/api/vocab")
def list_vocab(
    due_only: bool = Query(default=False),
    target_lang: str = Query(default="all"),
    q: str = Query(default=""),
) -> dict[str, Any]:
    conn = get_conn()
    try:
        now = utc_now_iso()
        sql = """
            SELECT w.*, v.title AS video_title, v.cefr_level AS video_cefr
            FROM vocabulary_items w
            JOIN videos v ON v.id = w.video_id
            WHERE 1=1
        """
        params: list[Any] = []
        if due_only:
            sql += " AND w.next_review_at IS NOT NULL AND w.next_review_at <= ?"
            params.append(now)
        if target_lang and target_lang != "all":
            sql += " AND w.target_lang = ?"
            params.append(target_lang)
        if q.strip():
            like = f"%{q.strip()}%"
            sql += " AND (w.word LIKE ? OR w.phonetic LIKE ? OR w.translation LIKE ?)"
            params.extend([like, like, like])
        sql += " ORDER BY CASE WHEN w.next_review_at IS NOT NULL AND w.next_review_at <= ? THEN 0 ELSE 1 END, w.created_at DESC"
        params.append(now)
        rows = conn.execute(sql, params).fetchall()
        items = []
        for r in rows:
            d = dict(r)
            d["is_due"] = bool(d["next_review_at"] and d["next_review_at"] <= now)
            items.append(d)
        return {"items": items, "due_count": _due_vocab_count(conn)}
    finally:
        conn.close()


@app.post("/api/vocab/{vocab_id}/review")
def review_vocab(vocab_id: str, body: VocabReviewRequest) -> dict[str, Any]:
    conn = get_conn()
    try:
        vr = conn.execute("SELECT * FROM vocabulary_items WHERE id = ?", (vocab_id,)).fetchone()
        if not vr:
            raise HTTPException(status_code=404, detail="Vocabulary item not found.")
        srs = compute_srs_next(float(vr["ease_factor"]), int(vr["interval_days"]), int(vr["repetitions"]), body.quality)
        conn.execute(
            """
            UPDATE vocabulary_items
            SET ease_factor = ?, interval_days = ?, repetitions = ?, mastery_level = ?, next_review_at = ?
            WHERE id = ?
            """,
            (
                srs["ease_factor"],
                srs["interval_days"],
                srs["repetitions"],
                srs["mastery_level"],
                srs["next_review_at"],
                vocab_id,
            ),
        )
        conn.commit()
        updated = conn.execute("SELECT * FROM vocabulary_items WHERE id = ?", (vocab_id,)).fetchone()
        return {"item": dict(updated), "due_count": _due_vocab_count(conn)}
    finally:
        conn.close()
