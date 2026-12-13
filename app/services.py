import html
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from typing import Any

LANG_LABELS = {
    "en": "English",
    "nl": "Dutch",
    "zh-Hans": "Mandarin",
    "zh-Hant": "Mandarin (Trad.)",
    "yue": "Cantonese",
}

DEMO_TRANSCRIPTS: dict[str, list[tuple[float, float, str, str, str]]] = {
    "zh-Hans": [
        (0, 14, "大家好，今天我们聊一聊如何通过自己喜欢的内容学语言。", "Dàjiā hǎo, jīntiān wǒmen liáo yì liáo rúhé tōngguò zìjǐ xǐhuan de nèiróng xué yǔyán.", "Hello everyone, today let's talk about learning a language through content you enjoy."),
        (14, 29, "当你对主题感兴趣时，大脑会更容易记住新词汇和表达。", "Dāng nǐ duì zhǔtí gǎn xìngqù shí, dànǎo huì gèng róngyì jìzhù xīn cíhuì hé biǎodá.", "When you are interested in the topic, your brain remembers new vocabulary and expressions more easily."),
        (29, 45, "第一遍看翻译字幕，先理解整段视频的语境和故事。", "Dì yī biàn kàn fānyì zìmù, xiān lǐjiě zhěng duàn shìpín de yǔjìng hé gùshi.", "On the first watch, read translated subtitles to understand the context and story of the whole video."),
        (45, 62, "第二遍换成目标语言字幕，把声音和文字慢慢对应起来。", "Dì èr biàn huànchéng mùbiāo yǔyán zìmù, bǎ shēngyīn hé wénzì mànmàn duìyìng qǐlái.", "On the second watch, switch to target-language subtitles and gradually connect sounds with characters."),
        (62, 78, "第三遍关掉所有字幕，测试自己真正的听力理解能力。", "Dì sān biàn guāndiào suǒyǒu zìmù, cèshì zìjǐ zhēnzhèng de tīnglì lǐjiě nénglì.", "On the third watch, turn off all subtitles to test your real listening comprehension."),
    ],
    "yue": [
        (0, 15, "大家好，今日我哋一齊傾吓點樣用有興趣嘅影片學外語。", "Daaigā hóu, gàmyaht ngóhdeih yātchàih kìngháh dím yéung yuhng yáuh hingcheui ge yíngpín hohk ngoihyúh.", "Hello everyone, today let's talk about how to learn a foreign language using videos you enjoy."),
        (15, 31, "第一次睇翻譯字幕，等自己明白成段片講緊乜嘢故事。", "Daih yāt chi tái fāanyihk jihmohk, dáng jihgéi mìhngbaahk sìhng dyuhn pín góng gán mātyéh gúsih.", "First time watch with translated subtitles so you understand what story the clip is telling."),
        (31, 48, "第二次轉做粵語字幕，留意每個詞彙嘅讀音同用法。", "Daih yih chi jyún jouh Yuhtyúh jihmohk, làuhyi múih go chìhwaih ge duhk yām tùng yuhngfaat.", "Second time switch to Cantonese subtitles, paying attention to each word's pronunciation and usage."),
        (48, 65, "第三次完全唔開字幕，專心訓練聽力同語感。", "Daih sāam chi yùhnchyùhn m̀h hōi jihmohk, jyūnsām fanlihn tīnglihk tùng yúhgám.", "Third time turn off subtitles completely, focusing on training your listening and language intuition."),
    ],
    "nl": [
        (0, 15, "Welkom! Vandaag ontdekken we hoe je een taal leert met video's die je leuk vindt.", "", "Welcome! Today we discover how to learn a language with videos you enjoy."),
        (15, 32, "De eerste keer kijk je met vertaalde ondertiteling om de context te begrijpen.", "", "The first time you watch with translated subtitles to understand the context."),
        (32, 49, "De tweede keer lees je mee in de doeltaal en herken je nieuwe woorden.", "", "The second time you read along in the target language and recognize new words."),
        (49, 66, "De derde keer luister je zonder ondertiteling voor echte luistervaardigheid.", "", "The third time you listen without subtitles for real listening skill."),
    ],
    "en": [
        (0, 15, "Welcome back! Today we explore how curiosity accelerates language acquisition.", "", "Welkom terug! Vandaag verkennen we hoe nieuwsgierigheid taalverwerving versnelt."),
        (15, 32, "First, watch with familiar subtitles so you absorb the big picture effortlessly.", "", "Kijk eerst met bekende ondertiteling zodat je het grote geheel moeiteloos opneemt."),
        (32, 49, "Second, follow the original captions to connect spoken rhythm with spelling.", "", "Volg daarna de originele ondertiteling om gesproken ritme aan spelling te koppelen."),
        (49, 66, "Finally, remove every caption and trust your ears to catch each phrase.", "", "Verwijder ten slotte alle ondertiteling en vertrouw op je oren om elke zin op te vangen."),
    ],
}


def parse_youtube_id(url_or_id: str) -> str | None:
    s = (url_or_id or "").strip()
    if not s:
        return None
    if re.fullmatch(r"[A-Za-z0-9_-]{11}", s):
        return s
    try:
        parsed = urllib.parse.urlparse(s if "://" in s else f"https://{s}")
        host = (parsed.netloc or "").lower()
        if "youtu.be" in host:
            vid = parsed.path.strip("/").split("/")[0]
            return vid if re.fullmatch(r"[A-Za-z0-9_-]{11}", vid) else None
        if "youtube.com" in host or "youtube-nocookie.com" in host:
            qs = urllib.parse.parse_qs(parsed.query)
            if "v" in qs and qs["v"]:
                vid = qs["v"][0]
                return vid if re.fullmatch(r"[A-Za-z0-9_-]{11}", vid) else None
            parts = [p for p in parsed.path.split("/") if p]
            if len(parts) >= 2 and parts[0] in ("shorts", "embed", "live"):
                vid = parts[1]
                return vid if re.fullmatch(r"[A-Za-z0-9_-]{11}", vid) else None
    except Exception:
        return None
    return None


def _parse_timestamp(ts: str) -> float:
    ts = ts.strip().replace(",", ".")
    parts = ts.split(":")
    if len(parts) == 3:
        return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
    if len(parts) == 2:
        return int(parts[0]) * 60 + float(parts[1])
    return float(parts[0])


def parse_transcript_text(raw_text: str) -> list[dict[str, Any]]:
    text = (raw_text or "").strip()
    if not text:
        return []

    # Try SRT / VTT cue blocks
    cue_pattern = re.compile(
        r"(\d{1,2}:\d{2}(?::\d{2})?[.,]\d{1,3})\s*-->\s*(\d{1,2}:\d{2}(?::\d{2})?[.,]\d{1,3})[^\n]*\n([\s\S]*?)(?=\n\s*\n|\Z)",
        re.MULTILINE,
    )
    matches = list(cue_pattern.finditer(text))
    if matches:
        lines = []
        for m in matches:
            start = _parse_timestamp(m.group(1))
            end = _parse_timestamp(m.group(2))
            body = re.sub(r"<[^>]+>", "", m.group(3)).replace("\n", " ").strip()
            if body:
                lines.append({"start_sec": round(start, 2), "end_sec": round(max(end, start + 2.0), 2), "target_text": body})
        if lines:
            return lines

    # Try `[0:12] text` or `0:12 text`
    ts_line_pattern = re.compile(r"^\[?(\d{1,2}:\d{2}(?::\d{2})?)\]?\s+(.+)$")
    ts_rows = []
    raw_lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    for ln in raw_lines:
        m = ts_line_pattern.match(ln)
        if m:
            ts_rows.append((_parse_timestamp(m.group(1)), m.group(2).strip()))
    if ts_rows:
        out = []
        for idx, (s, body) in enumerate(ts_rows):
            e = ts_rows[idx + 1][0] if idx + 1 < len(ts_rows) else s + 8.0
            out.append({"start_sec": round(s, 2), "end_sec": round(max(e, s + 2.0), 2), "target_text": body})
        return out

    # Plain sentences fallback: split by sentence boundaries & assign ~8s per line
    chunks = [c.strip() for c in re.split(r"(?<=[。！？.!?])\s+|\n+", text) if c.strip()]
    out = []
    cursor = 0.0
    for c in chunks:
        dur = max(4.0, min(14.0, len(c) * 0.25))
        out.append({"start_sec": round(cursor, 2), "end_sec": round(cursor + dur, 2), "target_text": c})
        cursor += dur
    return out


def _normalize_yt_lang(code: str, fallback: str) -> str:
    c = (code or "").lower()
    if c.startswith("nl"):
        return "nl"
    if c.startswith("en"):
        return "en"
    if c in ("yue", "zh-hk"):
        return "yue"
    if c in ("zh-hant", "zh-tw"):
        return "zh-Hant"
    if c.startswith("zh"):
        return "zh-Hans"
    return fallback


def fetch_youtube_metadata_and_captions(video_id: str, preferred_lang: str) -> dict[str, Any]:
    """Attempt live YouTube oEmbed + timedtext extraction; fall back cleanly if blocked/unavailable."""
    title = f"YouTube Study Lesson ({video_id})"
    channel = "YouTube Creator"
    thumb = f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg"
    captions: list[dict[str, Any]] = []
    caption_source = "none"
    detected_lang = preferred_lang

    try:
        oembed_url = f"https://www.youtube.com/oembed?url=https://www.youtube.com/watch?v={video_id}&format=json"
        req = urllib.request.Request(oembed_url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            meta = json.loads(resp.read().decode("utf-8"))
            title = meta.get("title") or title
            channel = meta.get("author_name") or channel
            thumb = meta.get("thumbnail_url") or thumb
    except Exception:
        pass

    # Try extracting caption tracks from watch page
    lang_prefs = {
        "zh-Hans": ["zh-Hans", "zh-CN", "zh", "zh-TW", "en"],
        "zh-Hant": ["zh-Hant", "zh-TW", "zh", "zh-HK", "en"],
        "yue": ["zh-HK", "yue", "zh-Hant", "zh-TW", "zh"],
        "nl": ["nl", "nl-NL", "en"],
        "en": ["en", "en-US", "en-GB"],
    }.get(preferred_lang, ["en", "nl", "zh-Hans", "zh-HK"])

    try:
        watch_url = f"https://www.youtube.com/watch?v={video_id}"
        req = urllib.request.Request(watch_url, headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "en-US,en;q=0.9"})
        with urllib.request.urlopen(req, timeout=6) as resp:
            page_html = resp.read().decode("utf-8", errors="ignore")
        m = re.search(r'"captionTracks":(\[.*?\])', page_html)
        if m:
            tracks = json.loads(m.group(1))
            chosen = None
            for pref in lang_prefs:
                for tr in tracks:
                    if tr.get("languageCode", "").lower().startswith(pref.lower()):
                        chosen = tr
                        break
                if chosen:
                    break
            if not chosen and tracks:
                chosen = tracks[0]
            if chosen and chosen.get("baseUrl"):
                detected_lang = _normalize_yt_lang(chosen.get("languageCode", ""), preferred_lang)
                cap_url = chosen["baseUrl"]
                with urllib.request.urlopen(urllib.request.Request(cap_url, headers={"User-Agent": "Mozilla/5.0"}), timeout=6) as cresp:
                    xml_bytes = cresp.read()
                root = ET.fromstring(xml_bytes)
                for elem in root.findall(".//text"):
                    s = float(elem.attrib.get("start", "0"))
                    d = float(elem.attrib.get("dur", "4"))
                    txt = html.unescape("".join(elem.itertext())).replace("\n", " ").strip()
                    if txt:
                        captions.append({"start_sec": round(s, 2), "end_sec": round(s + max(d, 1.5), 2), "target_text": txt})
                if captions:
                    caption_source = "youtube_captions"
    except Exception:
        pass

    return {
        "title": title,
        "channel_name": channel,
        "thumbnail_url": thumb,
        "captions": captions,
        "caption_source": caption_source,
        "detected_lang": detected_lang,
    }


def segment_lines(
    lines: list[dict[str, Any]],
    custom_start: int | None = None,
    custom_end: int | None = None,
    target_segment_sec: int = 135,
) -> list[dict[str, Any]]:
    if not lines:
        return []

    if custom_start is not None or custom_end is not None:
        cs = custom_start if custom_start is not None else int(lines[0]["start_sec"])
        ce = custom_end if custom_end is not None else int(lines[-1]["end_sec"])
        filtered = [ln for ln in lines if ln["end_sec"] > cs and ln["start_sec"] < ce]
        if not filtered:
            filtered = lines
        return [
            {
                "segment_index": 1,
                "title": f"Custom Clip · {_fmt_sec(cs)}–{_fmt_sec(ce)}",
                "start_sec": int(cs),
                "end_sec": int(max(ce, cs + 10)),
                "lines": filtered,
            }
        ]

    total_start = int(lines[0]["start_sec"])
    total_end = int(max(ln["end_sec"] for ln in lines))
    total_dur = max(1, total_end - total_start)

    # <= 3 minutes (180s) -> single segment
    if total_dur <= 180:
        return [
            {
                "segment_index": 1,
                "title": f"Segment 1 · Full Clip ({_fmt_sec(total_start)}–{_fmt_sec(total_end)})",
                "start_sec": total_start,
                "end_sec": total_end,
                "lines": lines,
            }
        ]

    # > 3 minutes -> auto-split into 1-3 minute study segments on caption boundaries
    segments: list[dict[str, Any]] = []
    cur_lines: list[dict[str, Any]] = []
    seg_start = total_start
    for ln in lines:
        cur_lines.append(ln)
        seg_dur = ln["end_sec"] - seg_start
        if seg_dur >= target_segment_sec and len(cur_lines) >= 3:
            seg_end = int(ln["end_sec"])
            idx = len(segments) + 1
            segments.append(
                {
                    "segment_index": idx,
                    "title": f"Segment {idx} · {_fmt_sec(seg_start)}–{_fmt_sec(seg_end)}",
                    "start_sec": int(seg_start),
                    "end_sec": seg_end,
                    "lines": cur_lines,
                }
            )
            cur_lines = []
            seg_start = seg_end

    if cur_lines:
        seg_end = int(cur_lines[-1]["end_sec"])
        idx = len(segments) + 1
        # Merge tiny trailing chunk (<35s) into previous segment if <= 190s
        if segments and (seg_end - seg_start) < 35 and (seg_end - segments[-1]["start_sec"]) <= 190:
            segments[-1]["lines"].extend(cur_lines)
            segments[-1]["end_sec"] = seg_end
            segments[-1]["title"] = f"Segment {segments[-1]['segment_index']} · {_fmt_sec(segments[-1]['start_sec'])}–{_fmt_sec(seg_end)}"
        else:
            segments.append(
                {
                    "segment_index": idx,
                    "title": f"Segment {idx} · {_fmt_sec(seg_start)}–{_fmt_sec(seg_end)}",
                    "start_sec": int(seg_start),
                    "end_sec": seg_end,
                    "lines": cur_lines,
                }
            )

    return segments


def _fmt_sec(sec: float) -> str:
    sec_i = max(0, int(sec))
    m, s = divmod(sec_i, 60)
    return f"{m}:{s:02d}"


GEMINI_MODEL = os.environ.get("LINGOLOOP_GEMINI_MODEL", "gemini-3.5-flash-lite")
ENV_FILE_PATH = os.environ.get(
    "LINGOLOOP_ENV_FILE",
    os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env"),
)


def _read_env_file_key(var_name: str = "GEMINI_API_KEY") -> str:
    try:
        if os.path.isfile(ENV_FILE_PATH):
            with open(ENV_FILE_PATH, "r", encoding="utf-8") as fh:
                for raw_line in fh:
                    line = raw_line.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    k, v = line.split("=", 1)
                    if k.strip() == var_name:
                        return v.strip().strip('"').strip("'")
    except Exception:
        pass
    return ""


def _resolve_gemini_api_key(api_key_override: str | None = None) -> str:
    override = (api_key_override or "").strip()
    if override:
        return override
    env_file_val = _read_env_file_key("GEMINI_API_KEY")
    if env_file_val:
        return env_file_val
    return (os.environ.get("GEMINI_API_KEY") or "").strip()


def _sanitize_error(msg: str, api_key: str) -> str:
    cleaned = msg or ""
    if api_key:
        for secret in (api_key, urllib.parse.quote(api_key, safe=""), urllib.parse.quote_plus(api_key)):
            if secret:
                cleaned = cleaned.replace(secret, "[REDACTED]")
    cleaned = re.sub(r"AIza[0-9A-Za-z_-]{10,}", "[REDACTED]", cleaned)
    cleaned = re.sub(r"AQ\.[0-9A-Za-z._-]{10,}", "[REDACTED]", cleaned)
    return cleaned


def _extract_http_error_detail(e: urllib.error.HTTPError) -> str:
    try:
        err_body = e.read().decode("utf-8", errors="ignore").strip()
        if err_body:
            try:
                err_json = json.loads(err_body)
                if isinstance(err_json, dict):
                    err_obj = err_json.get("error")
                    if isinstance(err_obj, dict) and err_obj.get("message"):
                        return str(err_obj["message"])
            except Exception:
                pass
            return err_body[:300]
    except Exception:
        pass
    return str(getattr(e, "reason", "Request failed"))


def _extract_gemini_text(body: dict[str, Any]) -> str:
    candidates = body.get("candidates")
    if not isinstance(candidates, list) or not candidates:
        prompt_fb = body.get("promptFeedback") or {}
        block_reason = prompt_fb.get("blockReason") if isinstance(prompt_fb, dict) else None
        if block_reason:
            raise ValueError(f"Gemini blocked prompt: {block_reason}")
        raise ValueError("Gemini returned no candidates")
    first = candidates[0] if isinstance(candidates[0], dict) else {}
    content = first.get("content") or {}
    parts = content.get("parts") or []
    if not isinstance(parts, list):
        raise ValueError("Gemini candidate missing content parts")
    text_chunks = [
        p.get("text", "")
        for p in parts
        if isinstance(p, dict) and not p.get("thought") and isinstance(p.get("text"), str)
    ]
    text = "\n".join(chunk for chunk in text_chunks if chunk).strip()
    if not text:
        raise ValueError("Gemini returned no non-thought text parts")
    return text


def _strip_code_fences(raw: str) -> str:
    cleaned = (raw or "").strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned).strip()
    return cleaned


def test_gemini_connection(api_key_override: str | None = None) -> dict[str, Any]:
    """Verify Gemini API key and connectivity without leaking secrets."""
    api_key = _resolve_gemini_api_key(api_key_override)
    if not api_key:
        return {
            "ok": False,
            "ai_mode": "fallback",
            "model": GEMINI_MODEL,
            "message": "No Gemini API key configured. Enter a key or set GEMINI_API_KEY.",
        }

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"
    payload = {
        "contents": [{"parts": [{"text": "Reply with OK."}]}],
        "generationConfig": {
            "temperature": 0,
            "maxOutputTokens": 16,
        },
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            text = _extract_gemini_text(body)
            return {
                "ok": True,
                "ai_mode": "gemini",
                "model": GEMINI_MODEL,
                "message": f"Connected to {GEMINI_MODEL} ({text[:30]}).",
            }
    except urllib.error.HTTPError as e:
        detail = _extract_http_error_detail(e)
        msg = _sanitize_error(f"Gemini HTTP {e.code}: {detail}".strip(), api_key)
        return {"ok": False, "ai_mode": "fallback", "model": GEMINI_MODEL, "message": msg}
    except urllib.error.URLError as e:
        msg = _sanitize_error(f"Gemini network error: {e.reason}", api_key)
        return {"ok": False, "ai_mode": "fallback", "model": GEMINI_MODEL, "message": msg}
    except Exception as e:
        msg = _sanitize_error(f"Gemini error: {e}", api_key)
        return {"ok": False, "ai_mode": "fallback", "model": GEMINI_MODEL, "message": msg}


def enrich_segment_with_gemini(
    lines: list[dict[str, Any]],
    native_lang: str,
    target_lang: str,
    cefr_level: str,
    api_key_override: str | None = None,
    source_lang: str | None = None,
) -> dict[str, Any]:
    """Translate lines (supporting both target-immersion and native-to-target scenarios), add Pinyin/Jyutping, and extract CEFR-leveled vocabulary."""
    effective_source = source_lang or target_lang
    if not lines:
        return _fallback_enrich(lines, native_lang, target_lang, cefr_level, ai_error=None, source_lang=effective_source)

    api_key = _resolve_gemini_api_key(api_key_override)
    if not api_key:
        return _fallback_enrich(
            lines,
            native_lang,
            target_lang,
            cefr_level,
            ai_error="No Gemini API key configured (set GEMINI_API_KEY or enter a key in Profile).",
            source_lang=effective_source,
        )

    is_native_to_target = effective_source != target_lang
    numbered_lines = [
        {
            "line_index": idx,
            "start_sec": ln.get("start_sec", 0),
            "end_sec": ln.get("end_sec", 0),
            "source_text": ln.get("source_text") or ln.get("target_text", ""),
        }
        for idx, ln in enumerate(lines)
    ]

    native_name = LANG_LABELS.get(native_lang, native_lang)
    target_name = LANG_LABELS.get(target_lang, target_lang)
    source_name = LANG_LABELS.get(effective_source, effective_source)

    if target_lang in ("zh-Hans", "zh-Hant"):
        phonetic_instr = (
            "Include accurate Mandarin Pinyin with tone marks (e.g. 'kāfēi') in both "
            "lines[].phonetic_text and vocab[].phonetic."
        )
    elif target_lang == "yue":
        phonetic_instr = (
            "Include accurate Cantonese Jyutping with tone numbers (e.g. 'jam2 caa4') in both "
            "lines[].phonetic_text and vocab[].phonetic."
        )
    else:
        phonetic_instr = "Set both lines[].phonetic_text and vocab[].phonetic to empty string ''."

    if target_lang == "zh-Hans":
        script_instr = "Keep all target_text and vocab[].word strictly in Simplified Chinese characters."
    elif target_lang in ("zh-Hant", "yue"):
        script_instr = "Keep all target_text and vocab[].word strictly in Traditional Chinese characters (never convert to Simplified)."
    else:
        script_instr = f"Keep all target_text and vocab[].word strictly in natural {target_name} orthography."

    if is_native_to_target:
        direction_instr = (
            f"The video's original lines (source_text) are in {source_name} (familiar to the learner).\n"
            f"- Translate every source_text line into natural, idiomatic {target_name} (matching CEFR {cefr_level} clarity) in lines[].target_text.\n"
            f"- Put the {native_name} text in lines[].translated_text (preserve source_text directly if {source_name} == {native_name}, otherwise translate into {native_name})."
        )
    else:
        direction_instr = (
            f"The video's original lines (source_text) are already in the target language ({target_name}).\n"
            f"- Preserve source_text verbatim in lines[].target_text.\n"
            f"- Translate every line naturally into {native_name} in lines[].translated_text."
        )

    prompt = (
        f"You are a precise language teacher for {target_name} (learner native language: {native_name}, CEFR level: {cefr_level}).\n"
        f"Given these numbered subtitle lines (each with line_index):\n{json.dumps(numbered_lines, ensure_ascii=False)}\n\n"
        f"Return strict JSON matching this schema:\n"
        f'{{"lines": [{{"line_index": 0, "target_text": "...", "phonetic_text": "...", "translated_text": "..."}}], '
        f'"vocab": [{{"word": "...", "phonetic": "...", "translation": "...", "part_of_speech": "noun|verb|adjective|adverb|phrase", "cefr_level": "{cefr_level}", "line_index": 0, "distractors": ["wrong1", "wrong2", "wrong3"]}}]}}\n'
        f"Rules:\n"
        f"- Output one entry in lines for every input line, preserving its exact line_index.\n"
        f"- {direction_instr}\n"
        f"- {phonetic_instr}\n"
        f"- {script_instr}\n"
        f"- Select 5 to 8 useful {target_name} vocabulary words/phrases matching CEFR {cefr_level}.\n"
        f"- Every vocab[].word MUST appear verbatim as an exact substring inside the output lines[line_index].target_text (so cloze blanking matches cleanly).\n"
        f"- Write every vocab[].translation strictly in {native_name}.\n"
        f"- Write 3 plausible wrong meaning distractors in vocab[].distractors strictly in {native_name}.\n"
        f"- Output JSON only, no markdown fences."
    )
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "temperature": 0.2,
        },
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
        method="POST",
    )

    ai_error: str | None = None
    try:
        with urllib.request.urlopen(req, timeout=40) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            raw_json = _strip_code_fences(_extract_gemini_text(body))
            parsed = json.loads(raw_json)
            if not isinstance(parsed, dict):
                raise ValueError("Gemini response JSON is not an object")
            parsed_lines = parsed.get("lines")
            parsed_vocab = parsed.get("vocab")
            if not isinstance(parsed_lines, list) or not isinstance(parsed_vocab, list):
                raise ValueError("Gemini response missing 'lines' or 'vocab' list")
            if not parsed_lines:
                raise ValueError("Gemini returned empty 'lines' list")
            if not all(isinstance(x, dict) for x in parsed_lines) or not all(isinstance(x, dict) for x in parsed_vocab):
                raise ValueError("Gemini response 'lines' or 'vocab' contains non-object entries")
            return {
                "ai_mode": "gemini",
                "ai_error": None,
                "lines": parsed_lines,
                "vocab": parsed_vocab,
            }
    except urllib.error.HTTPError as e:
        detail = _extract_http_error_detail(e)
        ai_error = _sanitize_error(f"Gemini HTTP {e.code}: {detail}".strip(), api_key)
    except urllib.error.URLError as e:
        ai_error = _sanitize_error(f"Gemini network error: {e.reason}", api_key)
    except Exception as e:
        ai_error = _sanitize_error(f"Gemini error: {e}", api_key)

    # Clean deterministic fallback when GEMINI_API_KEY is unset/invalid or offline
    return _fallback_enrich(lines, native_lang, target_lang, cefr_level, ai_error=ai_error, source_lang=effective_source)


def _fallback_enrich(
    lines: list[dict[str, Any]],
    native_lang: str,
    target_lang: str,
    cefr_level: str,
    ai_error: str | None = None,
    source_lang: str | None = None,
) -> dict[str, Any]:
    effective_source = source_lang or target_lang
    is_native_to_target = effective_source != target_lang
    target_name = LANG_LABELS.get(target_lang, target_lang)

    enriched_lines = []
    for idx, ln in enumerate(lines):
        raw_src = ln.get("source_text") or ln.get("target_text", "")
        if is_native_to_target:
            # Input is in source_lang (e.g. English) and learner wants target_lang (e.g. Dutch).
            # If parallel target_text+translated_text were pre-populated (e.g. DEMO_TRANSCRIPTS), keep both.
            if ln.get("translated_text") and ln.get("target_text") and ln.get("target_text") != ln.get("translated_text"):
                t_txt = ln["target_text"]
                trans = ln["translated_text"]
            else:
                trans = raw_src
                t_txt = f"[{target_name} translation requires Gemini API] {raw_src}"
        else:
            t_txt = ln.get("target_text", raw_src)
            trans = ln.get("translated_text") or f"[{LANG_LABELS.get(native_lang, native_lang)} translation] {t_txt}"

        phon = ln.get("phonetic_text", "")
        enriched_lines.append(
            {
                "line_index": idx,
                "start_sec": ln["start_sec"],
                "end_sec": ln["end_sec"],
                "target_text": t_txt,
                "phonetic_text": phon,
                "translated_text": trans,
            }
        )

    # Extract notable words/phrases from target_text lines
    vocab: list[dict[str, Any]] = []
    seen: set[str] = set()
    for idx, ln in enumerate(enriched_lines):
        txt = ln["target_text"]
        if target_lang in ("zh-Hans", "zh-Hant", "yue"):
            cjk_tokens = re.findall(r"[\u4e00-\u9fff]{2,3}", txt)
            candidates = cjk_tokens[:2]
        else:
            words = re.findall(r"[A-Za-zÀ-ÿ'-]{5,}", txt)
            candidates = sorted(set(words), key=len, reverse=True)[:2]

        for tok in candidates:
            low = tok.lower()
            if low in seen:
                continue
            seen.add(low)
            vocab.append(
                {
                    "word": tok,
                    "phonetic": ln["phonetic_text"].split(" ")[0] if ln["phonetic_text"] else "",
                    "translation": f"Key {target_name} term from line {idx + 1}",
                    "part_of_speech": "phrase" if len(tok) > 8 else "noun",
                    "cefr_level": cefr_level,
                    "line_index": idx,
                    "distractors": ["unrelated action", "background setting", "time expression"],
                }
            )
            if len(vocab) >= 6:
                break
        if len(vocab) >= 6:
            break

    return {"ai_mode": "fallback", "ai_error": ai_error, "lines": enriched_lines, "vocab": vocab}


def compute_srs_next(ease_factor: float, interval_days: int, repetitions: int, quality: int) -> dict[str, Any]:
    """SM-2 Spaced Repetition update (quality: 0=Again, 3=Hard, 4=Good, 5=Easy)."""
    ef = max(1.3, ease_factor + (0.1 - (5 - quality) * (0.08 + (5 - quality) * 0.02)))
    if quality < 3:
        reps = 0
        interval = 1
    else:
        if repetitions == 0:
            interval = 1
        elif repetitions == 1:
            interval = 3
        else:
            interval = max(1, round(interval_days * ef))
        reps = repetitions + 1

    next_dt = (datetime.now(timezone.utc) + timedelta(days=interval)).isoformat()
    mastery = min(5, reps)
    return {
        "ease_factor": round(ef, 2),
        "interval_days": interval,
        "repetitions": reps,
        "mastery_level": mastery,
        "next_review_at": next_dt,
    }
