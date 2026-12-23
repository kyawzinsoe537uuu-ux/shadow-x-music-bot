import asyncio
import json
import os
import re
import tempfile
import threading
import time

# Python 3.14 event loop fix for Pyrogram / Pyrofork
try:
    asyncio.get_event_loop()
except RuntimeError:
    asyncio.set_event_loop(asyncio.new_event_loop())

from flask import Flask
from pyrogram import Client, filters
from pyrogram.types import Message, ReplyKeyboardMarkup, ReplyKeyboardRemove
import yt_dlp

API_ID = int(os.environ.get("API_ID", "21169718"))
API_HASH = os.environ.get("API_HASH", "ecd5f5f839b83c4262d2a9b4bbbca095")
BOT_TOKEN = os.environ.get("BOT_TOKEN", "8349423592:AAHxNiJdEIUIKjBy5N5hvP8Rd3OMdSDh3LI")
OWNER_ID = int(os.environ.get("OWNER_ID", "8798123736"))
MAX_FILE_MB = 300
DATA_FILE = "bot_data.json"
COOKIE_FILE = "cookies.txt"

app = Client(
    "shadow_x_2gb_bot",
    api_id=API_ID,
    api_hash=API_HASH,
    bot_token=BOT_TOKEN,
)

owner_broadcast_mode = {}

OWNER_BUTTONS = {
    "📩 User တွေဆီ စာပို့ရန်",
    "👥 User စာရင်း",
    "✅ ပြီးပါပြီ",
    "❌ ပိတ်ရန်",
}

ANSI_ESCAPE = re.compile(r"\x1B\[[0-?]*[ -/]*[@-~]|\[\d+(?:;\d+)*m")
MM_DIGITS = str.maketrans("၀၁၂၃၄၅၆၇၈၉", "0123456789")
GENERIC_WORDS = [
    "အပိုင်း", "ပိုင်း", "part", "episode", "ep", "official",
    "audio", "video", "music", "song", "lyrics", "mv", "full", "hd",
]


def clean_error_text(text: str) -> str:
    return " ".join(ANSI_ESCAPE.sub("", text or "").split()).strip()


def normalize_text(text: str) -> str:
    t = (text or "").translate(MM_DIGITS).lower()
    t = re.sub(r"[^\w\u1000-\u109F\s]", " ", t)
    return " ".join(t.split())


def extract_core_query(query: str) -> str:
    q = normalize_text(query)
    for w in GENERIC_WORDS:
        q = q.replace(w, " ")
    q = re.sub(r"\b\d+\b", " ", q)
    return " ".join(q.split())


def match_score(query: str, title: str, uploader: str = "") -> int:
    q_norm = normalize_text(query)
    t_norm = normalize_text(f"{title} {uploader}")
    if not q_norm or not t_norm:
        return 0

    q_ns = q_norm.replace(" ", "")
    t_ns = t_norm.replace(" ", "")

    # 1. Exact full match (Burmese or English)
    if q_ns in t_ns:
        return 100

    # 2. Core keyword match (ignores generic words like အပိုင်း / part / numbers)
    core_q = extract_core_query(query)
    if not core_q:
        core_q = q_norm

    core_ns = core_q.replace(" ", "")
    if len(core_ns) >= 2 and core_ns in t_ns:
        # Bonus if episode/part number also matches
        nums = re.findall(r"\d+", q_norm)
        if nums and all(n in t_norm for n in nums):
            return 90
        return 75

    # 3. Token-by-token match (mostly for multi-word English or spaced Burmese)
    tokens = [tok for tok in core_q.split() if len(tok) >= 2]
    if tokens:
        matched = sum(1 for tok in tokens if tok in t_ns)
        ratio = matched / len(tokens)
        if ratio >= 0.6:
            return int(50 + ratio * 20)

    # No core match -> reject unrelated results (e.g. sermons matching only "အပိုင်း ၁")
    return 0


def today_key() -> str:
    return time.strftime("%Y-%m-%d", time.localtime())


def load_data() -> dict:
    if os.path.exists(DATA_FILE):
        try:
            with open(DATA_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            data = {}
    else:
        data = {}

    data.setdefault("users", [])
    data.setdefault("daily_usage", {})
    data.setdefault("total_usage", 0)
    return data


def save_data(data: dict):
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


bot_data = load_data()


def record_user(user_id: int):
    if user_id and user_id not in bot_data["users"]:
        bot_data["users"].append(user_id)
        save_data(bot_data)


def record_daily_use(user_id: int):
    record_user(user_id)
    day = today_key()
    daily = bot_data["daily_usage"].setdefault(day, {"count": 0, "users": []})
    daily["count"] += 1
    if user_id not in daily["users"]:
        daily["users"].append(user_id)
    bot_data["total_usage"] += 1
    save_data(bot_data)


def format_duration(seconds) -> str:
    if not seconds:
        return "Unknown"
    sec = int(seconds)
    hrs, rem = divmod(sec, 3600)
    mins, secs = divmod(rem, 60)
    return f"{hrs}:{mins:02d}:{secs:02d}" if hrs > 0 else f"{mins:02d}:{secs:02d}"


def owner_keyboard():
    return ReplyKeyboardMarkup(
        [
            ["📩 User တွေဆီ စာပို့ရန်", "👥 User စာရင်း"],
            ["✅ ပြီးပါပြီ", "❌ ပိတ်ရန်"],
        ],
        resize_keyboard=True,
    )


def _try_download_single(ydl_opts: dict, url_or_target: str, out_dir: str):
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(url_or_target, download=True)
        if not info:
            return None
        if "entries" in info and info["entries"]:
            info = info["entries"][0]
        if not info:
            return None

        title = info.get("title") or "Unknown Audio"
        artist = info.get("artist") or info.get("uploader") or info.get("channel") or "Unknown Artist"
        duration = int(info.get("duration") or 0)

        files = [
            os.path.join(out_dir, f)
            for f in os.listdir(out_dir)
            if os.path.isfile(os.path.join(out_dir, f)) and not f.endswith(".part")
        ]
        if not files:
            return None

        file_path = max(files, key=os.path.getsize)
        return file_path, title, artist, duration


def fetch_audio(query_or_url: str, out_dir: str):
    raw = query_or_url.strip()
    is_url = raw.startswith(("http://", "https://"))

    base_opts = {
        "outtmpl": os.path.join(out_dir, "song.%(ext)s"),
        "format": "bestaudio[ext=mp3]/bestaudio[ext=m4a]/bestaudio/best",
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "nocolor": True,
        "socket_timeout": 8,
        "retries": 1,
        "fragment_retries": 1,
        "concurrent_fragment_downloads": 8,
        "geo_bypass": True,
        "http_headers": {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36"
            )
        },
    }

    # 1. Direct URL ဆိုရင် တန်းဒေါင်းမယ်
    if is_url:
        opts = base_opts.copy()
        if os.path.exists(COOKIE_FILE):
            opts["cookiefile"] = COOKIE_FILE
        opts["extractor_args"] = {"youtube": {"player_client": ["tv_embedded", "android"]}}
        return _try_download_single(opts, raw, out_dir)

    # 2. Text Search -> SoundCloud မှာ ၁၀ ပုဒ် ရှာပြီး နာမည်တကယ်တူတာကိုပဲ ရွေးဒေါင်းမယ်
    search_opts = {
        "quiet": True,
        "no_warnings": True,
        "extract_flat": True,
        "socket_timeout": 8,
    }
    try:
        with yt_dlp.YoutubeDL(search_opts) as ydl:
            info = ydl.extract_info(f"scsearch10:{raw}", download=False)
            entries = (info or {}).get("entries") or []
    except Exception:
        entries = []

    scored_entries = []
    for entry in entries:
        url = entry.get("url") or entry.get("webpage_url")
        title = entry.get("title") or ""
        uploader = entry.get("uploader") or ""
        if not url:
            continue
        sc = match_score(raw, title, uploader)
        if sc > 0:
            scored_entries.append((sc, url))

    scored_entries.sort(key=lambda x: x[0], reverse=True)

    for _, url in scored_entries:
        try:
            res = _try_download_single(base_opts.copy(), url, out_dir)
            if res:
                return res
        except Exception:
            continue

    # 3. SoundCloud မှာ နာမည်တူ မရှိရင် YouTube ကို အမြန်တစ်ချက် ထပ်စမ်းမယ်
    yt_opts = base_opts.copy()
    if os.path.exists(COOKIE_FILE):
        yt_opts["cookiefile"] = COOKIE_FILE
    yt_opts["extractor_args"] = {"youtube": {"player_client": ["tv_embedded", "android"]}}

    try:
        return _try_download_single(yt_opts, f"ytsearch1:{raw}", out_dir)
    except Exception:
        return None


@app.on_message(filters.command("start"))
async def start_cmd(client: Client, message: Message):
    user_id = message.from_user.id if message.from_user else 0
    record_user(user_id)

    text = (
        "╔══════════════════════════╗\n"
        "   🎧 𝐒𝐇𝐀𝐃𝐎𝐖 𝐗 𝐌𝐔𝐒𝐈𝐂 & 𝐒𝐓𝐎𝐑𝐘 🎧\n"
        "╚══════════════════════════╝\n"
        "⚡ 300MB High-Speed Audio Mode\n\n"
        "📌 အသုံးပြုနည်း:\n"
        "▸ သီချင်းနာမည် / အဆိုတော်နာမည် (မြန်မာ / English) သို့မဟုတ် Link ကို ဒီ Chat ထဲ တိုက်ရိုက်ပို့ပေးပါ။\n"
        "▸ Telegram ထဲမှာတင် တန်းနားထောင်လို့ရမယ့် Audio ဖိုင်အဖြစ် ပြန်ပို့ပေးပါမယ်။\n\n"
        "💡 ဥပမာ: Shape of You | ထားခဲ့ | Doublej\n\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "🖤 Bot ကို အသုံးပြုပေးတဲ့ တစ်ဦးတစ်ယောက်ချင်းစီကို အထူးကျေးဇူးတင်ပါတယ်!"
    )

    if user_id == OWNER_ID:
        owner_broadcast_mode[OWNER_ID] = False
        await message.reply_text(text, reply_markup=owner_keyboard())
    else:
        await message.reply_text(text)


@app.on_message(filters.user(OWNER_ID) & filters.text & filters.regex(r"^(✅ ပြီးပါပြီ|❌ ပိတ်ရန်)$"))
async def exit_broadcast_or_panel(client: Client, message: Message):
    owner_broadcast_mode[OWNER_ID] = False
    if message.text == "❌ ပိတ်ရန်":
        await message.reply_text("✅ Panel ပိတ်လိုက်ပါပြီ။", reply_markup=ReplyKeyboardRemove())
    else:
        await message.reply_text("✅ စာပို့မုဒ်မှ ထွက်လိုက်ပါပြီ။", reply_markup=owner_keyboard())


@app.on_message(filters.user(OWNER_ID) & filters.text & filters.regex(r"^👥 User စာရင်း$"))
async def show_user_stats(client: Client, message: Message):
    owner_broadcast_mode[OWNER_ID] = False
    day = today_key()
    daily = bot_data["daily_usage"].get(day, {"count": 0, "users": []})
    other_users = [uid for uid in bot_data["users"] if uid != OWNER_ID]

    msg = (
        f"👥 SHADOW X MUSIC ({day})\n\n"
        f"• စုစုပေါင်း User (Owner မပါ): {len(other_users)} ယောက်\n"
        f"• မှတ်တမ်းရှိ စုစုပေါင်း ID: {len(bot_data['users'])} ခု\n"
        f"• ဒီနေ့ (၁ ရက်အတွင်း) အသုံးပြုမှု: {daily.get('count', 0)} ကြိမ်\n"
        f"• ဒီနေ့ အသုံးပြုခဲ့တဲ့ User: {len(daily.get('users', []))} ယောက်\n"
        f"• စုစုပေါင်း ရှာဖွေမှု: {bot_data.get('total_usage', 0)} ကြိမ်"
    )
    await message.reply_text(msg, reply_markup=owner_keyboard())


@app.on_message(filters.user(OWNER_ID) & filters.text & filters.regex(r"^📩 User တွေဆီ စာပို့ရန်$"))
async def ask_broadcast_content(client: Client, message: Message):
    targets = [uid for uid in bot_data["users"] if uid != OWNER_ID]
    if not targets:
        owner_broadcast_mode[OWNER_ID] = False
        await message.reply_text(
            "⚠️ ပို့ရန် User မရှိသေးပါ (0 ယောက်)။\n"
            "အခြား Telegram account တစ်ခုမှ Bot ကို /start နှိပ်ပြီးမှ စမ်းသပ်ပါ။",
            reply_markup=owner_keyboard(),
        )
        return

    owner_broadcast_mode[OWNER_ID] = True
    await message.reply_text(
        f"✍️ User {len(targets)} ယောက်ဆီ ပို့လိုသော စာ၊ ပုံ သို့မဟုတ် Forward message ကို ပို့လိုက်ပါ။\n"
        f"(ပြီးရင် ✅ ပြီးပါပြီ နှိပ်ပါ)",
        reply_markup=owner_keyboard(),
    )


@app.on_message(
    filters.user(OWNER_ID)
    & ~filters.command(["start"])
    & ~filters.me
    & ~filters.bot
    & (filters.text | filters.photo | filters.animation | filters.video | filters.audio | filters.voice | filters.document)
)
async def handle_owner_message(client: Client, message: Message):
    text = (message.text or "").strip()
    if text in OWNER_BUTTONS or "ကို အမြန်ရှာဖွေနေပါသည်" in text:
        return

    if owner_broadcast_mode.get(OWNER_ID) is True:
        targets = [uid for uid in bot_data["users"] if uid != OWNER_ID]
        if not targets:
            owner_broadcast_mode[OWNER_ID] = False
            await message.reply_text("⚠️ ပို့ရန် User မရှိသေးပါ။", reply_markup=owner_keyboard())
            return

        status = await message.reply_text(f"📤 User {len(targets)} ယောက်ဆီ ပို့ပေးနေပါသည်...")
        sent_ok = 0
        sent_fail = 0
        is_forwarded = bool(message.forward_date or message.forward_from or message.forward_from_chat)

        for uid in targets:
            try:
                if is_forwarded:
                    await message.forward(uid)
                else:
                    await message.copy(uid)
                sent_ok += 1
                await asyncio.sleep(0.05)
            except Exception:
                sent_fail += 1

        try:
            await status.edit_text(
                f"✅ ပို့ပြီးပါပြီ!\n• အောင်မြင်: {sent_ok} ယောက်\n• မရောက်: {sent_fail} ယောက်"
            )
        except Exception:
            pass
        return

    if text and not text.startswith("/"):
        await process_song_request(message)


@app.on_message(filters.text & ~filters.user(OWNER_ID) & ~filters.me & ~filters.bot & ~filters.regex(r"^/"))
async def handle_user_song(client: Client, message: Message):
    if "ကို အမြန်ရှာဖွေနေပါသည်" in (message.text or ""):
        return
    await process_song_request(message)


async def process_song_request(message: Message):
    user_id = message.from_user.id if message.from_user else 0
    record_daily_use(user_id)

    query = message.text.strip()
    status = await message.reply_text(f"🔎 {query} ကို အမြန်ရှာဖွေနေပါသည်...")

    with tempfile.TemporaryDirectory() as tmp_dir:
        try:
            loop = asyncio.get_running_loop()
            result = await loop.run_in_executor(None, fetch_audio, query, tmp_dir)
            if not result:
                try:
                    await status.edit_text(
                        f"⚠️ \"{query}\" နဲ့ ကိုက်ညီတဲ့ သီချင်း/ဇာတ်လမ်း ရှာမတွေ့ပါ။\n"
                        f"အခြားနာမည် (သို့) အဆိုတော်နာမည် ထည့်ပြီး စမ်းကြည့်ပါ။"
                    )
                except Exception:
                    pass
                return

            file_path, title, artist, duration = result
            size_mb = os.path.getsize(file_path) / (1024 * 1024)

            if size_mb > MAX_FILE_MB:
                try:
                    await status.edit_text(
                        f"⚠️ ဖိုင်ဆိုဒ် ({size_mb:.1f} MB) က သတ်မှတ်ထားသော {MAX_FILE_MB} MB limit ထက် ကျော်နေပါသည်။"
                    )
                except Exception:
                    pass
                return

            try:
                await status.edit_text(f"🎧 {title} ({size_mb:.1f} MB) ပို့ပေးနေပါသည်...")
            except Exception:
                pass

            caption = (
                f"🎵 သီချင်း/ဇာတ်လမ်းနာမည်: {title}\n"
                f"🎤 သီချင်းဆိုသူ/တင်သူ: {artist}\n"
                f"⏱️ ကြာချိန်: {format_duration(duration)}\n"
                f"📦 ဖိုင်ဆိုဒ်: {size_mb:.1f} MB\n\n"
                f"🖤 Bot ကို အသုံးပြုပေးတဲ့ တစ်ဦးတစ်ယောက်ချင်းစီကို အထူးကျေးဇူးတင်ပါတယ်!"
            )

            await message.reply_audio(
                audio=file_path,
                caption=caption,
                title=title,
                performer=artist,
                duration=duration if duration else None,
            )
            try:
                await status.delete()
            except Exception:
                pass

        except Exception as e:
            err_text = clean_error_text(str(e))
            try:
                await status.edit_text(f"⚠️ ရှာမတွေ့ပါ (သို့) Server ခေတ္တအခက်အခဲရှိနေပါသည်။\n{err_text[:200]}")
            except Exception:
                pass


web_app = Flask(__name__)


@web_app.route("/")
def home():
    return "SHADOW X 300MB Music Bot is alive", 200


def run_web():
    port = int(os.environ.get("PORT", "10000"))
    web_app.run(host="0.0.0.0", port=port)


if __name__ == "__main__":
    threading.Thread(target=run_web, daemon=True).start()
    print("SHADOW X 300MB Music Bot is running...")
    app.run()
