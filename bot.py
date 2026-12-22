import asyncio
import json
import os
import re
import tempfile
import threading
import time
import urllib.parse

# Python 3.14 event loop fix for Pyrogram / Pyrofork
try:
    asyncio.get_event_loop()
except RuntimeError:
    asyncio.set_event_loop(asyncio.new_event_loop())

from flask import Flask
from pyrogram import Client, filters
from pyrogram.types import Message, ReplyKeyboardMarkup, ReplyKeyboardRemove
import requests
import yt_dlp

API_ID = int(os.environ.get("API_ID", "21169718"))
API_HASH = os.environ.get("API_HASH", "ecd5f5f839b83c4262d2a9b4bbbca095")
BOT_TOKEN = os.environ.get("BOT_TOKEN", "8349423592:AAHxNiJdEIUIKjBy5N5hvP8Rd3OMdSDh3LI")
OWNER_ID = int(os.environ.get("OWNER_ID", "8798123736"))
MAX_FILE_MB = 300
DATA_FILE = "bot_data.json"
COOKIE_FILE = "cookies.txt"

PIPED_INSTANCES = [
    "https://pipedapi.kavin.rocks",
    "https://pipedapi.adminforge.de",
    "https://pipedapi.tokhmi.xyz",
]

INVIDIOUS_INSTANCES = [
    "https://inv.nadeko.net",
    "https://invidious.nerdvpn.de",
    "https://yewtu.be",
]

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
YT_ID_RE = re.compile(r"(?:v=|youtu\.be/|shorts/|embed/)([A-Za-z0-9_-]{11})")


def clean_error_text(text: str) -> str:
    return " ".join(ANSI_ESCAPE.sub("", text or "").split()).strip()


def extract_video_id(text: str):
    m = YT_ID_RE.search(text or "")
    return m.group(1) if m else None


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


def _download_stream_to_file(url: str, out_path: str):
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/131.0.0.0 Safari/537.36"
        )
    }
    max_bytes = MAX_FILE_MB * 1024 * 1024
    downloaded = 0
    with requests.get(url, headers=headers, stream=True, timeout=30) as r:
        r.raise_for_status()
        with open(out_path, "wb") as f:
            for chunk in r.iter_content(chunk_size=65536):
                if chunk:
                    downloaded += len(chunk)
                    if downloaded > max_bytes:
                        raise ValueError(f"FILE_TOO_LARGE:{downloaded / (1024 * 1024):.1f}")
                    f.write(chunk)
    return out_path


def _fetch_via_piped(query_or_url: str, out_dir: str):
    video_id = extract_video_id(query_or_url)
    for base in PIPED_INSTANCES:
        try:
            vid = video_id
            if not vid:
                sr = requests.get(
                    f"{base}/search",
                    params={"q": query_or_url, "filter": "videos"},
                    timeout=12,
                )
                sr.raise_for_status()
                items = sr.json().get("items") or []
                for item in items:
                    u = item.get("url") or ""
                    if "/watch?v=" in u:
                        vid = u.split("v=")[-1].split("&")[0]
                        break
            if not vid:
                continue

            dr = requests.get(f"{base}/streams/{vid}", timeout=12)
            dr.raise_for_status()
            data = dr.json()
            streams = data.get("audioStreams") or []
            if not streams:
                continue

            streams.sort(key=lambda s: s.get("bitrate") or 0)
            chosen = streams[0]
            for s in streams:
                if "m4a" in (s.get("mimeType") or "") or (s.get("format") or "").upper() == "M4A":
                    chosen = s
                    break

            stream_url = chosen.get("url")
            if not stream_url:
                continue

            out_path = os.path.join(out_dir, "song.m4a")
            _download_stream_to_file(stream_url, out_path)
            title = data.get("title") or "Unknown Audio"
            artist = data.get("uploader") or "Unknown Artist"
            duration = int(data.get("duration") or 0)
            return out_path, title, artist, duration
        except Exception as e:
            if "FILE_TOO_LARGE:" in str(e):
                raise
            continue
    return None


def _fetch_via_invidious(query_or_url: str, out_dir: str):
    video_id = extract_video_id(query_or_url)
    for base in INVIDIOUS_INSTANCES:
        try:
            vid = video_id
            if not vid:
                sr = requests.get(
                    f"{base}/api/v1/search",
                    params={"q": query_or_url, "type": "video"},
                    timeout=12,
                )
                sr.raise_for_status()
                items = sr.json() or []
                if items and isinstance(items, list):
                    vid = items[0].get("videoId")
            if not vid:
                continue

            dr = requests.get(f"{base}/api/v1/videos/{vid}", timeout=12)
            dr.raise_for_status()
            data = dr.json()
            formats = data.get("adaptiveFormats") or []
            audio_formats = [f for f in formats if (f.get("type") or "").startswith("audio/") and f.get("url")]
            if not audio_formats:
                continue

            chosen = audio_formats[0]
            for f in audio_formats:
                if "mp4" in (f.get("type") or "") or "m4a" in (f.get("container") or ""):
                    chosen = f
                    break

            out_path = os.path.join(out_dir, "song.m4a")
            _download_stream_to_file(chosen["url"], out_path)
            title = data.get("title") or "Unknown Audio"
            artist = data.get("author") or "Unknown Artist"
            duration = int(data.get("lengthSeconds") or 0)
            return out_path, title, artist, duration
        except Exception as e:
            if "FILE_TOO_LARGE:" in str(e):
                raise
            continue
    return None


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
    target = raw if raw.startswith(("http://", "https://")) else f"ytsearch1:{raw}"

    client_sets = [
        ["tv_embedded", "web_safari", "mweb"],
        ["android", "ios"],
        ["tv", "default"],
    ]

    last_err = None
    for clients in client_sets:
        opts = {
            "outtmpl": os.path.join(out_dir, "song.%(ext)s"),
            "format": "bestaudio[ext=m4a]/bestaudio[abr<=96]/bestaudio/best",
            "noplaylist": True,
            "quiet": True,
            "no_warnings": True,
            "nocolor": True,
            "socket_timeout": 15,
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
        if os.path.exists(COOKIE_FILE):
            opts["cookiefile"] = COOKIE_FILE
        opts["extractor_args"] = {"youtube": {"player_client": clients}}

        try:
            result = _try_download_single(opts, target, out_dir)
            if result:
                return result
        except Exception as e:
            last_err = e
            continue

    # Fallback 1: Piped API
    piped_res = _fetch_via_piped(raw, out_dir)
    if piped_res:
        return piped_res

    # Fallback 2: Invidious API
    inv_res = _fetch_via_invidious(raw, out_dir)
    if inv_res:
        return inv_res

    if last_err:
        raise last_err
    raise yt_dlp.utils.DownloadError("Failed to extract any player response")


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
        "▸ သီချင်းနာမည် / ဇာတ်လမ်းနာမည် သို့မဟုတ် YouTube Link ကို ဒီ Chat ထဲ တိုက်ရိုက်ပို့ပေးပါ။\n"
        "▸ ဖိုင်ဆိုဒ် 300MB အထိရှိတဲ့ အသံဇာတ်လမ်းရှည်တွေကိုပါ တစ်ဖိုင်တည်း Audio အနေနဲ့ တိုက်ရိုက်နားထောင်နိုင်အောင် ပြန်ပို့ပေးပါမယ်။\n\n"
        "💡 ဥပမာ: Shape of You | တာတေ အပိုင်း ၁\n\n"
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
                    await status.edit_text("⚠️ ရှာမတွေ့ပါ။ အခြားနာမည် သို့မဟုတ် link ဖြင့် စမ်းကြည့်ပါ။")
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

        except ValueError as e:
            if "FILE_TOO_LARGE:" in str(e):
                sz = str(e).split(":")[-1]
                msg = f"⚠️ ဖိုင်ဆိုဒ် ({sz} MB) က သတ်မှတ်ထားသော {MAX_FILE_MB} MB limit ထက် ကျော်နေပါသည်။"
            else:
                msg = f"❌ အခက်အခဲရှိနေပါသည်:\n{str(e)[:300]}"
            try:
                await status.edit_text(msg)
            except Exception:
                pass
        except yt_dlp.utils.DownloadError as e:
            err_text = clean_error_text(str(e))
            if "Failed to extract any player response" in err_text:
                msg = (
                    "⚠️ YouTube၊ Piped နဲ့ Invidious API အားလုံး ခေတ္တပိတ်နေပါသည်။\n"
                    "ခဏစောင့်ပြီး ပြန်စမ်းကြည့်ပါ။"
                )
            else:
                msg = f"❌ ရယူရာတွင် error ဖြစ်ပါသည်:\n{err_text[:300]}"
            try:
                await status.edit_text(msg)
            except Exception:
                pass
        except Exception as e:
            err_text = clean_error_text(str(e))
            try:
                await status.edit_text(f"❌ အခက်အခဲရှိနေပါသည်:\n{err_text[:300]}")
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
