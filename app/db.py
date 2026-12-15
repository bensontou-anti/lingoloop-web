import hashlib
import hmac
import json
import os
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

DB_PATH = Path(
    os.environ.get(
        "LINGOLOOP_DB_PATH",
        str(Path(__file__).resolve().parent.parent / "data" / "lingoloop.db"),
    )
)

DEFAULT_INTERESTS = ["daily", "cooking", "tech", "travel"]
GUEST_USER_ID = "guest"
TEST_USER_ID = "test-learner"
TEST_USER_EMAIL = "test@lingoloop.app"
TEST_USER_PASSWORD = "lingoloop123"
TEST_USER_DISPLAY_NAME = "Alex (Test Learner)"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000)
    return f"pbkdf2_sha256${salt}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    if not stored_hash or not isinstance(stored_hash, str):
        return False
    parts = stored_hash.split("$")
    if len(parts) != 3 or parts[0] != "pbkdf2_sha256":
        return False
    _, salt, expected_hex = parts
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), 100_000)
    return hmac.compare_digest(dk.hex(), expected_hex)


def get_conn() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db() -> None:
    conn = get_conn()
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS user_profile (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                native_lang TEXT NOT NULL DEFAULT 'en',
                target_lang TEXT NOT NULL DEFAULT 'zh-Hans',
                cefr_level TEXT NOT NULL DEFAULT 'B1',
                chinese_script TEXT NOT NULL DEFAULT 'simplified',
                show_phonetics INTEGER NOT NULL DEFAULT 1,
                interests TEXT NOT NULL DEFAULT '["daily","cooking","tech","travel"]',
                onboarding_completed INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY,
                email TEXT UNIQUE NOT NULL,
                display_name TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                native_lang TEXT NOT NULL DEFAULT 'en',
                target_lang TEXT NOT NULL DEFAULT 'zh-Hans',
                cefr_level TEXT NOT NULL DEFAULT 'B1',
                chinese_script TEXT NOT NULL DEFAULT 'simplified',
                show_phonetics INTEGER NOT NULL DEFAULT 1,
                interests TEXT NOT NULL DEFAULT '["daily","cooking","tech","travel"]',
                onboarding_completed INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS auth_sessions (
                token TEXT PRIMARY KEY,
                user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS videos (
                id TEXT PRIMARY KEY,
                youtube_id TEXT NOT NULL,
                youtube_url TEXT NOT NULL,
                title TEXT NOT NULL,
                channel_name TEXT NOT NULL,
                thumbnail_url TEXT NOT NULL,
                source_lang TEXT NOT NULL,
                target_lang TEXT NOT NULL,
                cefr_level TEXT NOT NULL,
                category TEXT NOT NULL,
                duration_sec INTEGER NOT NULL,
                is_starter INTEGER NOT NULL DEFAULT 0,
                owner_user_id TEXT,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS video_segments (
                id TEXT PRIMARY KEY,
                video_id TEXT NOT NULL REFERENCES videos(id) ON DELETE CASCADE,
                segment_index INTEGER NOT NULL,
                title TEXT NOT NULL,
                start_sec INTEGER NOT NULL,
                end_sec INTEGER NOT NULL,
                watch1_pct REAL NOT NULL DEFAULT 0,
                watch2_pct REAL NOT NULL DEFAULT 0,
                watch3_pct REAL NOT NULL DEFAULT 0,
                watch1_buckets TEXT NOT NULL DEFAULT '[]',
                watch2_buckets TEXT NOT NULL DEFAULT '[]',
                watch3_buckets TEXT NOT NULL DEFAULT '[]',
                session1_done INTEGER NOT NULL DEFAULT 0,
                session2_done INTEGER NOT NULL DEFAULT 0,
                session3_done INTEGER NOT NULL DEFAULT 0,
                session1_score INTEGER NOT NULL DEFAULT 0,
                session2_score INTEGER NOT NULL DEFAULT 0,
                session3_score INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS user_segment_progress (
                user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                segment_id TEXT NOT NULL REFERENCES video_segments(id) ON DELETE CASCADE,
                watch1_pct REAL NOT NULL DEFAULT 0,
                watch2_pct REAL NOT NULL DEFAULT 0,
                watch3_pct REAL NOT NULL DEFAULT 0,
                watch1_buckets TEXT NOT NULL DEFAULT '[]',
                watch2_buckets TEXT NOT NULL DEFAULT '[]',
                watch3_buckets TEXT NOT NULL DEFAULT '[]',
                session1_done INTEGER NOT NULL DEFAULT 0,
                session2_done INTEGER NOT NULL DEFAULT 0,
                session3_done INTEGER NOT NULL DEFAULT 0,
                session1_score INTEGER NOT NULL DEFAULT 0,
                session2_score INTEGER NOT NULL DEFAULT 0,
                session3_score INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (user_id, segment_id)
            );

            CREATE TABLE IF NOT EXISTS subtitle_lines (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                segment_id TEXT NOT NULL REFERENCES video_segments(id) ON DELETE CASCADE,
                line_index INTEGER NOT NULL,
                start_sec REAL NOT NULL,
                end_sec REAL NOT NULL,
                target_text TEXT NOT NULL,
                phonetic_text TEXT NOT NULL DEFAULT '',
                translated_text TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS vocabulary_items (
                id TEXT PRIMARY KEY,
                segment_id TEXT NOT NULL REFERENCES video_segments(id) ON DELETE CASCADE,
                video_id TEXT NOT NULL REFERENCES videos(id) ON DELETE CASCADE,
                target_lang TEXT NOT NULL,
                word TEXT NOT NULL,
                phonetic TEXT NOT NULL DEFAULT '',
                translation TEXT NOT NULL,
                part_of_speech TEXT NOT NULL DEFAULT 'noun',
                cefr_level TEXT NOT NULL DEFAULT 'B1',
                context_sentence TEXT NOT NULL,
                context_phonetic TEXT NOT NULL DEFAULT '',
                context_translation TEXT NOT NULL,
                clip_start_sec REAL NOT NULL DEFAULT 0,
                clip_end_sec REAL NOT NULL DEFAULT 5,
                distractors TEXT NOT NULL DEFAULT '[]',
                ease_factor REAL NOT NULL DEFAULT 2.5,
                interval_days INTEGER NOT NULL DEFAULT 0,
                repetitions INTEGER NOT NULL DEFAULT 0,
                mastery_level INTEGER NOT NULL DEFAULT 0,
                next_review_at TEXT,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS user_vocab_progress (
                user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                vocab_id TEXT NOT NULL REFERENCES vocabulary_items(id) ON DELETE CASCADE,
                ease_factor REAL NOT NULL DEFAULT 2.5,
                interval_days INTEGER NOT NULL DEFAULT 0,
                repetitions INTEGER NOT NULL DEFAULT 0,
                mastery_level INTEGER NOT NULL DEFAULT 0,
                next_review_at TEXT,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (user_id, vocab_id)
            );
            """
        )

        # Safe column migrations for existing DBs
        video_cols = {row["name"] for row in conn.execute("PRAGMA table_info(videos)").fetchall()}
        if "owner_user_id" not in video_cols:
            conn.execute("ALTER TABLE videos ADD COLUMN owner_user_id TEXT")
        if "caption_source" not in video_cols:
            conn.execute("ALTER TABLE videos ADD COLUMN caption_source TEXT NOT NULL DEFAULT ''")
        if "caption_lang" not in video_cols:
            conn.execute("ALTER TABLE videos ADD COLUMN caption_lang TEXT NOT NULL DEFAULT ''")

        now = utc_now_iso()

        # Ensure default legacy user_profile row exists
        profile_row = conn.execute("SELECT * FROM user_profile WHERE id = 1").fetchone()
        if not profile_row:
            conn.execute(
                """
                INSERT INTO user_profile (
                    id, native_lang, target_lang, cefr_level, chinese_script,
                    show_phonetics, interests, onboarding_completed, updated_at
                ) VALUES (1, 'en', 'zh-Hans', 'B1', 'simplified', 1, ?, 0, ?)
                """,
                (json.dumps(DEFAULT_INTERESTS), now),
            )
            profile_row = conn.execute("SELECT * FROM user_profile WHERE id = 1").fetchone()

        # Seed starter lessons if videos table is empty
        count = conn.execute("SELECT COUNT(*) AS c FROM videos").fetchone()["c"]
        if count == 0:
            _seed_starter_videos(conn)

        # Ensure fallback guest user exists (preserving any existing user_profile settings)
        guest_row = conn.execute("SELECT id FROM users WHERE id = ?", (GUEST_USER_ID,)).fetchone()
        if not guest_row:
            conn.execute(
                """
                INSERT INTO users (
                    id, email, display_name, password_hash, native_lang, target_lang,
                    cefr_level, chinese_script, show_phonetics, interests,
                    onboarding_completed, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    GUEST_USER_ID,
                    "guest@lingoloop.local",
                    "Guest",
                    hash_password(secrets.token_hex(24)),
                    profile_row["native_lang"],
                    profile_row["target_lang"],
                    profile_row["cefr_level"],
                    profile_row["chinese_script"],
                    profile_row["show_phonetics"],
                    profile_row["interests"],
                    profile_row["onboarding_completed"],
                    now,
                    profile_row["updated_at"],
                ),
            )

        # Seed/migrate guest progress if not yet populated
        guest_seg_cnt = conn.execute(
            "SELECT COUNT(*) AS c FROM user_segment_progress WHERE user_id = ?",
            (GUEST_USER_ID,),
        ).fetchone()["c"]
        if guest_seg_cnt == 0:
            existing_segs = conn.execute(
                """
                SELECT * FROM video_segments
                WHERE watch1_pct > 0 OR watch2_pct > 0 OR watch3_pct > 0
                   OR session1_done = 1 OR session2_done = 1 OR session3_done = 1
                """
            ).fetchall()
            for s in existing_segs:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO user_segment_progress (
                        user_id, segment_id, watch1_pct, watch2_pct, watch3_pct,
                        watch1_buckets, watch2_buckets, watch3_buckets,
                        session1_done, session2_done, session3_done,
                        session1_score, session2_score, session3_score, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        GUEST_USER_ID,
                        s["id"],
                        s["watch1_pct"],
                        s["watch2_pct"],
                        s["watch3_pct"],
                        s["watch1_buckets"],
                        s["watch2_buckets"],
                        s["watch3_buckets"],
                        s["session1_done"],
                        s["session2_done"],
                        s["session3_done"],
                        s["session1_score"],
                        s["session2_score"],
                        s["session3_score"],
                        s["updated_at"],
                    ),
                )

        guest_vocab_cnt = conn.execute(
            "SELECT COUNT(*) AS c FROM user_vocab_progress WHERE user_id = ?",
            (GUEST_USER_ID,),
        ).fetchone()["c"]
        if guest_vocab_cnt == 0:
            seeded_vocabs = conn.execute(
                "SELECT * FROM vocabulary_items WHERE next_review_at IS NOT NULL OR repetitions > 0 OR mastery_level > 0"
            ).fetchall()
            for v in seeded_vocabs:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO user_vocab_progress (
                        user_id, vocab_id, ease_factor, interval_days,
                        repetitions, mastery_level, next_review_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        GUEST_USER_ID,
                        v["id"],
                        v["ease_factor"],
                        v["interval_days"],
                        v["repetitions"],
                        v["mastery_level"],
                        v["next_review_at"],
                        now,
                    ),
                )

        # Seed test login account with initial learning progress
        test_row = conn.execute("SELECT id FROM users WHERE id = ?", (TEST_USER_ID,)).fetchone()
        if not test_row:
            conn.execute(
                """
                INSERT INTO users (
                    id, email, display_name, password_hash, native_lang, target_lang,
                    cefr_level, chinese_script, show_phonetics, interests,
                    onboarding_completed, created_at, updated_at
                ) VALUES (?, ?, ?, ?, 'en', 'zh-Hans', 'B1', 'simplified', 1, ?, 1, ?, ?)
                """,
                (
                    TEST_USER_ID,
                    TEST_USER_EMAIL,
                    TEST_USER_DISPLAY_NAME,
                    hash_password(TEST_USER_PASSWORD),
                    json.dumps(DEFAULT_INTERESTS),
                    now,
                    now,
                ),
            )

        # Seed initial progress for test-learner on taipei-coffee-seg-1
        taipei_seg = conn.execute(
            "SELECT id FROM video_segments WHERE id = 'taipei-coffee-seg-1'"
        ).fetchone()
        if taipei_seg:
            test_seg_cnt = conn.execute(
                "SELECT COUNT(*) AS c FROM user_segment_progress WHERE user_id = ?",
                (TEST_USER_ID,),
            ).fetchone()["c"]
            if test_seg_cnt == 0:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO user_segment_progress (
                        user_id, segment_id, watch1_pct, watch2_pct, watch3_pct,
                        watch1_buckets, watch2_buckets, watch3_buckets,
                        session1_done, session2_done, session3_done,
                        session1_score, session2_score, session3_score, updated_at
                    ) VALUES (?, 'taipei-coffee-seg-1', 100.0, 60.0, 0.0, ?, ?, '[]', 0, 0, 0, 0, 0, 0, ?)
                    """,
                    (
                        TEST_USER_ID,
                        json.dumps(list(range(75))),
                        json.dumps(list(range(45))),
                        now,
                    ),
                )

        test_vocab_cnt = conn.execute(
            "SELECT COUNT(*) AS c FROM user_vocab_progress WHERE user_id = ?",
            (TEST_USER_ID,),
        ).fetchone()["c"]
        if test_vocab_cnt == 0:
            due_past = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
            due_future = (datetime.now(timezone.utc) + timedelta(days=3)).isoformat()
            for vid_id, ef, ivl, reps, mastery, next_rev in (
                ("taipei-coffee-seg-1-w-1", 2.6, 6, 3, 3, due_future),
                ("taipei-coffee-seg-1-w-2", 2.5, 1, 1, 1, due_past),
            ):
                if conn.execute("SELECT id FROM vocabulary_items WHERE id = ?", (vid_id,)).fetchone():
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO user_vocab_progress (
                            user_id, vocab_id, ease_factor, interval_days,
                            repetitions, mastery_level, next_review_at, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (TEST_USER_ID, vid_id, ef, ivl, reps, mastery, next_rev, now),
                    )

        conn.commit()
    finally:
        conn.close()


def _seed_starter_videos(conn: sqlite3.Connection) -> None:
    now = utc_now_iso()
    due_past = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
    due_future = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()

    starters: list[dict[str, Any]] = [
        {
            "id": "taipei-coffee",
            "youtube_id": "M7lc1UVf-VE",
            "youtube_url": "https://www.youtube.com/watch?v=M7lc1UVf-VE",
            "title": "Inside Taipei's Quietest Pour-Over Coffee Roastery",
            "channel_name": "Taipei Craft Stories",
            "thumbnail_url": "/static/thumbs/taipei_coffee.jpg",
            "source_lang": "zh-Hans",
            "target_lang": "zh-Hans",
            "cefr_level": "B1",
            "category": "daily",
            "duration_sec": 75,
            "segments": [
                {
                    "id": "taipei-coffee-seg-1",
                    "segment_index": 1,
                    "title": "Segment 1 · Morning Roastery Ritual",
                    "start_sec": 0,
                    "end_sec": 75,
                    "lines": [
                        (0, 12, "每天早上七点，我们在巷口的小店开始烘焙咖啡豆。", "Měitiān zǎoshang qī diǎn, wǒmen zài xiàngkǒu de xiǎodiàn kāishǐ hōngbèi kāfēidòu.", "Every morning at seven, we start roasting coffee beans in our little alley shop."),
                        (12, 25, "手冲咖啡最重要的是控制水温和倒水的节奏。", "Shǒuchōng kāfēi zuì zhòngyào de shì kòngzhì shuǐwēn hé dàoshuǐ de jiézòu.", "The most important thing in pour-over coffee is controlling water temperature and pouring rhythm."),
                        (25, 38, "很多客人喜欢坐在吧台旁，安静地闻着刚磨好的香气。", "Hěnduō kèrén xǐhuan zuò zài bātái páng, ānjìng de wénzhe gāng móhǎo de xiāngqì.", "Many guests like sitting by the bar, quietly smelling the freshly ground aroma."),
                        (38, 51, "这支来自阿里山的浅焙豆，带着淡淡的乌龙茶香。", "Zhè zhī láizì Ālǐshān de qiǎnbèi dòu, dàizhe dàndàn de wūlóngchá xiāng.", "This light-roast bean from Alishan carries a subtle oolong tea fragrance."),
                        (51, 63, "慢下来品味一杯咖啡，其实是在照顾自己的生活节奏。", "Màn xiàlái pǐnwèi yì bēi kāfēi, qíshí shì zài zhàogù zìjǐ de shēnghuó jiézòu.", "Slowing down to savor a cup of coffee is really caring for your own pace of life."),
                        (63, 75, "欢迎你推开门，点一杯属于今天早上的风味。", "Huānyíng nǐ tuīkāi mén, diǎn yì bēi shǔyú jīntiān zǎoshang de fēngwèi.", "Welcome to push open the door and order a flavor that belongs to this morning."),
                    ],
                    "vocab": [
                        ("烘焙", "hōngbèi", "to roast (coffee/bakery)", "verb", "B1", 0, 12, 0, ["to grind", "to filter", "to ferment"]),
                        ("手冲", "shǒuchōng", "pour-over (hand-brewed)", "noun", "B1", 12, 25, 1, ["espresso", "cold brew", "instant coffee"]),
                        ("控制", "kòngzhì", "to control / regulate", "verb", "B1", 12, 25, 1, ["to ignore", "to measure", "to pour"]),
                        ("节奏", "jiézòu", "rhythm / pace", "noun", "B1", 12, 25, 1, ["temperature", "flavor", "silence"]),
                        ("香气", "xiāngqì", "aroma / fragrance", "noun", "B1", 25, 38, 2, ["steam", "bitterness", "ceramic"]),
                        ("品味", "pǐnwèi", "to savor / appreciate", "verb", "B1", 51, 63, 4, ["to rush", "to stir", "to pack"]),
                    ],
                }
            ],
        },
        {
            "id": "amsterdam-cycling",
            "youtube_id": "2Vv-BfVoq4g",
            "youtube_url": "https://www.youtube.com/watch?v=2Vv-BfVoq4g",
            "title": "Morning Commute Through Amsterdam's Canal Ring",
            "channel_name": "Fiets & Stad",
            "thumbnail_url": "/static/thumbs/amsterdam_cycling.jpg",
            "source_lang": "nl",
            "target_lang": "nl",
            "cefr_level": "A2",
            "category": "travel",
            "duration_sec": 195,
            "segments": [
                {
                    "id": "amsterdam-cycling-seg-1",
                    "segment_index": 1,
                    "title": "Segment 1 · Setting Off by Canal",
                    "start_sec": 0,
                    "end_sec": 95,
                    "lines": [
                        (0, 16, "Goedemorgen! Vandaag fietsen we langs de Prinsengracht naar het centrum.", "", "Good morning! Today we cycle along the Prinsengracht toward the city center."),
                        (16, 32, "In Amsterdam hebben fietsers bijna altijd hun eigen fietspad.", "", "In Amsterdam, cyclists almost always have their own bike lane."),
                        (32, 48, "Let bij de brug goed op: voetgangers steken hier vaak plotseling over.", "", "Pay close attention by the bridge: pedestrians often cross suddenly here."),
                        (48, 65, "Even bellen om te laten weten dat je eraan komt is heel normaal.", "", "Ringing your bell briefly to let people know you're coming is completely normal."),
                        (65, 80, "Onderweg stoppen we bij een kleine bakkerij voor een verse stroopwafel.", "", "Along the way we stop at a small bakery for a fresh stroopwafel."),
                        (80, 95, "Met een beetje tegenwind duurt de rit vijf minuten langer.", "", "With a bit of headwind, the ride takes five minutes longer."),
                    ],
                    "vocab": [
                        ("fietspad", "fietspad", "bike lane / cycle path", "noun", "A2", 16, 32, 1, ["crosswalk", "tram track", "sidewalk"]),
                        ("voetgangers", "voetgangers", "pedestrians", "noun", "A2", 32, 48, 2, ["drivers", "tourists", "bridges"]),
                        ("plotseling", "plotseling", "suddenly", "adverb", "A2", 32, 48, 2, ["slowly", "rarely", "carefully"]),
                        ("onderweg", "onderweg", "on the way", "adverb", "A2", 65, 80, 4, ["backwards", "inside", "afterwards"]),
                        ("tegenwind", "tegenwind", "headwind", "noun", "A2", 80, 95, 5, ["sunshine", "traffic jam", "raincoat"]),
                    ],
                },
                {
                    "id": "amsterdam-cycling-seg-2",
                    "segment_index": 2,
                    "title": "Segment 2 · Parking at Central Station",
                    "start_sec": 95,
                    "end_sec": 195,
                    "lines": [
                        (95, 115, "Bij het Centraal Station is er een enorme ondergrondse fietsenstalling.", "", "At Central Station there is an enormous underground bicycle parking garage."),
                        (115, 138, "Zet je fiets altijd op twee sloten, dat voorkomt vervelende verrassingen.", "", "Always lock your bike with two locks; that prevents unpleasant surprises."),
                        (138, 160, "Daarna pakken we de pont over het IJ naar Amsterdam-Noord.", "", "After that we take the ferry across the IJ to Amsterdam North."),
                        (160, 195, "De overtocht is gratis en geeft je het mooiste uitzicht op de skyline.", "", "The crossing is free and gives you the best view of the skyline."),
                    ],
                    "vocab": [
                        ("ondergrondse", "ondergrondse", "underground", "adjective", "A2", 95, 115, 0, ["crowded", "wooden", "temporary"]),
                        ("fietsenstalling", "fietsenstalling", "bicycle parking facility", "noun", "A2", 95, 115, 0, ["train platform", "ticket office", "repair shop"]),
                        ("voorkomt", "voorkomt", "prevents", "verb", "B1", 115, 138, 1, ["causes", "forgets", "repeats"]),
                        ("overtocht", "overtocht", "ferry crossing", "noun", "A2", 160, 195, 3, ["departure", "ticket gate", "bicycle bell"]),
                    ],
                },
            ],
        },
        {
            "id": "hongkong-dimsum",
            "youtube_id": "jNQXAC9IVRw",
            "youtube_url": "https://www.youtube.com/watch?v=jNQXAC9IVRw",
            "title": "How Traditional Bamboo Steamers Shape Dim Sum",
            "channel_name": "Canton Kitchen Notes",
            "thumbnail_url": "/static/thumbs/hongkong_dimsum.jpg",
            "source_lang": "yue",
            "target_lang": "yue",
            "cefr_level": "B1",
            "category": "cooking",
            "duration_sec": 210,
            "segments": [
                {
                    "id": "hongkong-dimsum-seg-1",
                    "segment_index": 1,
                    "title": "Segment 1 · Morning Yum Cha & Bamboo Steamers",
                    "start_sec": 0,
                    "end_sec": 105,
                    "lines": [
                        (0, 18, "早晨！去飲茶最緊要係一壺熱茶同幾籠新鮮點心。", "Zóusàn! Heoi jámchà zeoi gánjiu hai jāt wù jiht chà tùng géi lùng sànsìn dímsàm.", "Good morning! Going for dim sum is all about a pot of hot tea and a few baskets of fresh dim sum."),
                        (18, 36, "傳統師傅會用竹蒸籠，因為竹可以吸收多餘嘅水蒸氣。", "Cyùntúng sìfú wúi juhng jùk jìnglùng, jànwaih jùk hóyí kàpsàu dòyù ge séoijìnghei.", "Traditional masters use bamboo steamers because bamboo absorbs excess steam."),
                        (36, 56, "咁樣蝦餃皮先至唔會變淋，依然保持晶瑩剔透。", "Gámyéung hàgáau péi sìnjì m̀h wúi bin làm, jìjìn bóuchì jìngjìng tìktau.", "That way the shrimp dumpling skin won't turn soggy and stays translucent."),
                        (56, 80, "蒸燒賣嘅火候要猛，大約六分鐘就要即刻上枱。", "Jìng sìumáai ge fóhauh jiu máahng, daaiyéuk luhk fànjùng jauh jiu jìkhàak séuhng tói.", "The heat for steaming siu mai needs to be strong; after about six minutes it must go straight to the table."),
                        (80, 105, "食之前記得先斟茶，再用筷子輕輕夾起。", "Sihk jìchìn geidàk sìn jàm chà, zoi juhng faaijí hènghèng gaap héi.", "Before eating, remember to pour tea first, then gently pick it up with chopsticks."),
                    ],
                    "vocab": [
                        ("飲茶", "jámchà", "to go for dim sum & tea", "verb", "A2", 0, 18, 0, ["to cook dinner", "to brew coffee", "to buy groceries"]),
                        ("竹蒸籠", "jùk jìnglùng", "bamboo steamer", "noun", "B1", 18, 36, 1, ["clay pot", "frying pan", "tea kettle"]),
                        ("吸收", "kàpsàu", "to absorb", "verb", "B1", 18, 36, 1, ["to release", "to boil", "to freeze"]),
                        ("晶瑩剔透", "jìngjìng tìktau", "crystal clear / translucent", "idiom", "B2", 36, 56, 2, ["crispy golden", "spicy hot", "thick and chewy"]),
                        ("火候", "fóhauh", "heat control / cooking timing", "noun", "B1", 56, 80, 3, ["seasoning", "ingredients", "tableware"]),
                    ],
                },
                {
                    "id": "hongkong-dimsum-seg-2",
                    "segment_index": 2,
                    "title": "Segment 2 · Tea Etiquette at the Table",
                    "start_sec": 105,
                    "end_sec": 210,
                    "lines": [
                        (105, 130, "當人哋幫你斟茶嘅時候，可以用兩隻手指輕輕叩枱面。", "Dòng jàndeih bòng néih jàm chà ge sìhauh, hóyí juhng léuhng jek sáují hènghèng kau tói mín.", "When someone pours tea for you, you can lightly tap the table with two fingers."),
                        (130, 160, "呢個動作代表多謝，係廣東茶樓好有意思嘅禮儀。", "Nìgo duhngjok doihbíu dòjeh, hai Gwóngdùng chàlàuh hóu yáuh jisì ge láihjì.", "This gesture means thank you; it's a meaningful etiquette in Cantonese teahouses."),
                        (160, 210, "一盅兩件，慢慢傾偈，就係最地道嘅香港早晨。", "Jāt jùng léuhng gihn, maahnmáahn kìnggái, jauh hai zeoi deihdouh ge Hèunggóng zóusàn.", "One pot of tea and two dim sum dishes, chatting slowly—that's the most authentic Hong Kong morning."),
                    ],
                    "vocab": [
                        ("斟茶", "jàm chà", "to pour tea", "verb", "A2", 105, 130, 0, ["to order food", "to pay the bill", "to wash cups"]),
                        ("禮儀", "láihjì", "etiquette / manners", "noun", "B1", 130, 160, 1, ["recipe", "menu", "decoration"]),
                        ("傾偈", "kìnggái", "to chat / converse", "verb", "B1", 160, 210, 2, ["to hurry", "to argue", "to whisper"]),
                        ("地道", "deihdouh", "authentic / local", "adjective", "B1", 160, 210, 2, ["expensive", "modern", "crowded"]),
                    ],
                },
            ],
        },
        {
            "id": "shenzhen-robotics",
            "youtube_id": "aqz-KE-bpKQ",
            "youtube_url": "https://www.youtube.com/watch?v=aqz-KE-bpKQ",
            "title": "Designing Tactile Voice Interfaces in Shenzhen",
            "channel_name": "Hardware Weekly CN",
            "thumbnail_url": "/static/thumbs/shenzhen_robotics.jpg",
            "source_lang": "zh-Hans",
            "target_lang": "zh-Hans",
            "cefr_level": "B2",
            "category": "tech",
            "duration_sec": 120,
            "segments": [
                {
                    "id": "shenzhen-robotics-seg-1",
                    "segment_index": 1,
                    "title": "Segment 1 · Hardware Prototyping in Huaqiangbei",
                    "start_sec": 0,
                    "end_sec": 120,
                    "lines": [
                        (0, 24, "在深圳做硬件原型，最大的优势就是迭代速度非常快。", "Zài Shēnzhèn zuò yìngjiàn yuánxíng, zuì dà de yōushì jiùshì diédài sùdù fēicháng kuài.", "The biggest advantage of building hardware prototypes in Shenzhen is how fast iteration is."),
                        (24, 48, "上午画好结构图纸，下午就能在工厂拿到铝合金外壳。", "Shàngwǔ huàhǎo jiégòu túzhǐ, xiàwǔ jiù néng zài gōngchǎng nádào lǚhéjīn wàiké.", "Draw the structural blueprints in the morning, and by afternoon you can pick up the aluminum shell from the factory."),
                        (48, 72, "我们在智能音箱上保留了物理旋钮，让交互更有触感。", "Wǒmen zài zhìnéng yīnxiāng shàng bǎoliú le wùlǐ xuánniǔ, ràng jiāohù gèng yǒu chùgǎn.", "We kept a physical rotary dial on the smart speaker so interaction feels more tactile."),
                        (72, 96, "即使语音识别准确率很高，用户依然喜欢清脆的机械反馈。", "Jíshǐ yǔyīn shíbié zhǔnquèlǜ hěn gāo, yònghù yīrán xǐhuan qīngcuì de jīxiè fǎnkuì.", "Even when speech recognition accuracy is high, users still love crisp mechanical feedback."),
                        (96, 120, "好的科技产品，应该安静地融入日常生活的背景里。", "Hǎo de kējì chǎnpǐn, yīnggāi ānjìng de róngrù rìcháng shēnghuó de bèijǐng lǐ.", "Great tech products should blend quietly into the background of everyday life."),
                    ],
                    "vocab": [
                        ("原型", "yuánxíng", "prototype", "noun", "B2", 0, 24, 0, ["blueprint", "factory", "warranty"]),
                        ("迭代", "diédài", "iteration / to iterate", "noun", "B2", 0, 24, 0, ["shipping", "marketing", "assembly"]),
                        ("交互", "jiāohù", "interaction (UX)", "noun", "B2", 48, 72, 2, ["battery", "frequency", "material"]),
                        ("准确率", "zhǔnquèlǜ", "accuracy rate", "noun", "B2", 72, 96, 3, ["volume", "latency", "weight"]),
                        ("反馈", "fǎnkuì", "feedback", "noun", "B1", 72, 96, 3, ["shortcut", "power cord", "packaging"]),
                    ],
                }
            ],
        },
        {
            "id": "rotterdam-architecture",
            "youtube_id": "YE7VzlLtp-4",
            "youtube_url": "https://www.youtube.com/watch?v=YE7VzlLtp-4",
            "title": "Adaptive Timber Offices in Rotterdam Harbor",
            "channel_name": "Bouw & Ruimte",
            "thumbnail_url": "/static/thumbs/rotterdam_architecture.jpg",
            "source_lang": "nl",
            "target_lang": "nl",
            "cefr_level": "B1",
            "category": "business",
            "duration_sec": 110,
            "segments": [
                {
                    "id": "rotterdam-architecture-seg-1",
                    "segment_index": 1,
                    "title": "Segment 1 · Circular Construction in Rotterdam",
                    "start_sec": 0,
                    "end_sec": 110,
                    "lines": [
                        (0, 22, "Dit oude pakhuis aan de Maas is volledig gerenoveerd met duurzaam hout.", "", "This old warehouse along the Meuse has been completely renovated with sustainable timber."),
                        (22, 45, "Steeds meer Nederlandse bedrijven kiezen voor circulaire kantoorruimte.", "", "More and more Dutch companies are choosing circular office spaces."),
                        (45, 70, "Alle houten balken kunnen later weer losgemaakt en hergebruikt worden.", "", "All wooden beams can later be detached and reused again."),
                        (70, 90, "Dankzij de grote ramen bespaart het gebouw veel energie op verlichting.", "", "Thanks to the large windows, the building saves a lot of energy on lighting."),
                        (90, 110, "Zo ontstaat een prettige werkplek met respect voor de omgeving.", "", "This creates a pleasant workplace with respect for the surroundings."),
                    ],
                    "vocab": [
                        ("duurzaam", "duurzaam", "sustainable", "adjective", "B1", 0, 22, 0, ["temporary", "crowded", "noisy"]),
                        ("circulaire", "circulaire", "circular (reusable)", "adjective", "B1", 22, 45, 1, ["narrow", "expensive", "traditional"]),
                        ("hergebruikt", "hergebruikt", "reused", "verb", "B1", 45, 70, 2, ["painted", "demolished", "exported"]),
                        ("verlichting", "verlichting", "lighting", "noun", "B1", 70, 90, 3, ["heating", "furniture", "parking"]),
                    ],
                }
            ],
        },
        {
            "id": "london-vinyl",
            "youtube_id": "tgbNymZ7vqY",
            "youtube_url": "https://www.youtube.com/watch?v=tgbNymZ7vqY",
            "title": "Inside an Independent Jazz Pressing Studio in Soho",
            "channel_name": "Sound & Groove",
            "thumbnail_url": "/static/thumbs/london_vinyl.jpg",
            "source_lang": "en",
            "target_lang": "en",
            "cefr_level": "B2",
            "category": "music",
            "duration_sec": 100,
            "segments": [
                {
                    "id": "london-vinyl-seg-1",
                    "segment_index": 1,
                    "title": "Segment 1 · Cutting the Master Lacquer",
                    "start_sec": 0,
                    "end_sec": 100,
                    "lines": [
                        (0, 20, "Every vinyl record begins with a lathe cutting microscopic grooves into a lacquer disc.", "", "Elke vinylplaat begint met een draaibank die microscopische groeven in een lakschijf snijdt."),
                        (20, 42, "Our mastering engineer adjusts the warmth and dynamic range before pressing begins.", "", "Onze mastering-engineer past de warmte en het dynamisch bereik aan voordat het persen begint."),
                        (42, 65, "Independent labels come here because small runs let musicians experiment freely.", "", "Onafhankelijke labels komen hier omdat kleine oplagen muzikanten vrij laten experimenteren."),
                        (65, 85, "When the needle drops on a quiet Sunday afternoon, you hear the room breathe.", "", "Wanneer de naald op een rustige zondagmiddag neerkomt, hoor je de ruimte ademen."),
                        (85, 100, "That tactile ritual is why physical music refuses to fade away.", "", "Dat tastbare ritueel is de reden waarom fysieke muziek niet verdwijnt."),
                    ],
                    "vocab": [
                        ("grooves", "/ɡruːvz/", "groeven (tracks cut into a record)", "noun", "B2", 0, 20, 0, ["speakers", "headphones", "microphones"]),
                        ("dynamic range", "/daɪˈnæmɪk reɪndʒ/", "dynamisch bereik (contrast between quiet and loud)", "noun", "B2", 20, 42, 1, ["album cover", "concert ticket", "bass guitar"]),
                        ("experiment", "/ɪkˈsperɪmənt/", "experimenteren (try new ideas)", "verb", "B1", 42, 65, 2, ["rehearse", "cancel", "memorize"]),
                        ("tactile", "/ˈtæktaɪl/", "tastbaar (physical to touch)", "adjective", "B2", 85, 100, 4, ["digital", "invisible", "silent"]),
                    ],
                }
            ],
        },
    ]

    for v in starters:
        conn.execute(
            """
            INSERT INTO videos (
                id, youtube_id, youtube_url, title, channel_name, thumbnail_url,
                source_lang, target_lang, cefr_level, category, duration_sec, is_starter, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)
            """,
            (
                v["id"],
                v["youtube_id"],
                v["youtube_url"],
                v["title"],
                v["channel_name"],
                v["thumbnail_url"],
                v["source_lang"],
                v["target_lang"],
                v["cefr_level"],
                v["category"],
                v["duration_sec"],
                now,
            ),
        )
        for seg in v["segments"]:
            conn.execute(
                """
                INSERT INTO video_segments (
                    id, video_id, segment_index, title, start_sec, end_sec, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (seg["id"], v["id"], seg["segment_index"], seg["title"], seg["start_sec"], seg["end_sec"], now),
            )
            for idx, (s, e, tgt, phon, trans) in enumerate(seg["lines"]):
                conn.execute(
                    """
                    INSERT INTO subtitle_lines (
                        segment_id, line_index, start_sec, end_sec, target_text, phonetic_text, translated_text
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (seg["id"], idx, s, e, tgt, phon, trans),
                )
            for v_idx, (word, phon, trans, pos, cefr, cs, ce, line_idx, distractors) in enumerate(seg["vocab"]):
                line = seg["lines"][line_idx]
                vid_item_id = f"{seg['id']}-w-{v_idx+1}"
                # Seed a couple of due SRS words on the first lesson so Word Bank shows active review items
                next_rev = due_past if (v["id"] == "taipei-coffee" and v_idx < 3) else (due_future if v["id"] == "taipei-coffee" else None)
                reps = 1 if (v["id"] == "taipei-coffee" and v_idx < 3) else 0
                conn.execute(
                    """
                    INSERT INTO vocabulary_items (
                        id, segment_id, video_id, target_lang, word, phonetic, translation,
                        part_of_speech, cefr_level, context_sentence, context_phonetic,
                        context_translation, clip_start_sec, clip_end_sec, distractors,
                        repetitions, mastery_level, next_review_at, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        vid_item_id,
                        seg["id"],
                        v["id"],
                        v["target_lang"],
                        word,
                        phon,
                        trans,
                        pos,
                        cefr,
                        line[2],
                        line[3],
                        line[4],
                        cs,
                        ce,
                        json.dumps(distractors),
                        reps,
                        reps,
                        next_rev,
                        now,
                    ),
                )
