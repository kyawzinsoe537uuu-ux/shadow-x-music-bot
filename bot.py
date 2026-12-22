import os
import json
import asyncio
import threading
from datetime import datetime
import yt_dlp
from flask import Flask
from pyrogram import Client, filters
from pyrogram.types import ReplyKeyboardMarkup, ReplyKeyboardRemove

# ================= CONFIG =================
API_ID = int(os.environ.get("API_ID", 21169718))
API_HASH = os.environ.get("API_HASH", "ecd5f5f839b83c4262d2a9b4bbbca095")
BOT_TOKEN = os.environ.get("BOT_TOKEN", "8349423592:AAHxNiJdEIUIKjBy5N5hvP8Rd3OMdSDh3LI")
OWNER_ID = int(os.environ.get("OWNER_ID", 8798123736))

MAX_FILE_SIZE_MB = 300
STATS_FILE = "stats.json"
DOWNLOAD_DIR = "downloads"
os.makedirs(DOWNLOAD_DIR, exist_ok=True)

# ================= FLASK SERVER (FOR RENDER) =================
web_app = Flask(__name__)

@web_app.route("/")
def home():
    return "SHADOW X MUSIC & STORY Bot is Running!"

def run_web():
    port = int(os.environ.get("PORT", 10000))
    web_app.run(host="0.0.0.0", port=port)

# ================= STATS & USER MANAGEMENT =================
def load_stats():
    today = datetime.now().strftime("%Y-%m-%d")
    default_data = {
        "users": [],
        "total_searches": 0,
        "daily_date": today,
        "daily_usage": 0,
        "daily_users": []
    }
    if os.path.exists(STATS_FILE):
        try:
            with open(STATS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            if data.get("daily_date") != today:
                data["daily_date"] = today
                data["daily_usage"] = 0
                data["daily_users"] = []
            return data
        except Exception:
            return default_data
    return default_data

def save_stats(data):
    with open(STATS_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)

def record_activity(user_id, is_search=False):
    data = load_stats()
    if user_id not in data["users"]:
        data["users"].append(user_id)
    if is_search:
        data["total_searches"] += 1
        data["daily_usage"] += 1
        if user_id not in data["daily_users"]:
            data["daily_users"].append(user_id)
    save_stats(data)

# ================= NO-COOKIE DOWNLOADER =================
def download_audio_no_cookie(query, file_prefix):
    """Cookie မလိုဘဲ YouTube Clients အမျိုးမျိုး + SoundCloud နဲ့ စမ်းဒေါင်းမယ်"""
    is_url = query.startswith("http://") or query.startswith("https://")
    
    # စမ်းသပ်မယ့် နည်းလမ်းများ (တစ်ခုမရရင် နောက်တစ်ခု အလိုအလျောက်ပြောင်းမယ်)
    attempts = [
        {"search": query if is_url else f"ytsearch1:{query}", "clients": ["ios"]},
        {"search": query if is_url else f"ytsearch1:{query}", "clients": ["tv"]},
        {"search": query if is_url else f"ytsearch1:{query}", "clients": ["android_vr"]},
        {"search": query if is_url else f"ytsearch1:{query}", "clients": ["mweb"]},
    ]
    # Link မဟုတ်ဘဲ နာမည်နဲ့ရှာတာဆိုရင် YouTube အကုန်ပိတ်နေရင် SoundCloud ကနေ ထပ်ရှာမယ်
    if not is_url:
        attempts.append({"search": f"scsearch1:{query}", "clients": None})

    last_error = None
    for attempt in attempts:
        ydl_opts = {
            'format': 'bestaudio[ext=m4a]/bestaudio/best',
            'outtmpl': f'{file_prefix}.%(ext)s',
            'noplaylist': True,
            'quiet': True,
            'no_warnings': True,
            'geo_bypass': True,
            'nocheckcertificate': True,
        }
        if attempt["clients"]:
            ydl_opts['extractor_args'] = {
                'youtube': {
                    'player_client': attempt["clients"]
                }
            }

        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(attempt["search"], download=True)
                if 'entries' in info:
                    if not info['entries']:
                        continue
                    info = info['entries'][0]
                fname = ydl.prepare_filename(info)
                if os.path.exists(fname) and os.path.getsize(fname) > 0:
                    return (
                        fname,
                        info.get('title', query),
                        int(info.get('duration') or 0),
                        info.get('uploader', 'SHADOW X')
                    )
        except Exception as e:
            last_error = str(e)
            continue

    raise Exception(last_error or "ရှာမတွေ့ပါ။")

# ================= BOT INIT =================
app = Client(
    "shadow_x_music_bot",
    api_id=API_ID,
    api_hash=API_HASH,
    bot_token=BOT_TOKEN,
    in_memory=True
)

owner_broadcast_mode = False

OWNER_KEYBOARD = ReplyKeyboardMarkup(
    [
        ["📢 User တွေဆီ စာပို့ရန်", "👥 User စာရင်း"],
        ["✅ ပြီးပါပြီ", "❌ ပိတ်ရန်"]
    ],
    resize_keyboard=True
)

WELCOME_TEXT = (
    "╔════════════════════════╗\n"
    "  🎧 **SHADOW X MUSIC & STORY** 🎧\n"
    "╚════════════════════════╝\n\n"
    "⚡ **300MB High-Speed Audio Mode**\n\n"
    "📌 **အသုံးပြုနည်း**\n"
    "▸ သီချင်းနာမည် / အဆိုတော်နာမည် သို့မဟုတ် Link ကို ဒီ Chat ထဲ တိုက်ရိုက်ပို့ပေးပါ။\n"
    "▸ Telegram ထဲမှာတင် တန်းနားထောင်လို့ရမယ့် Audio ဖိုင်အဖြစ် ပြန်ပို့ပေးပါမယ်။\n\n"
    "💡 ဥပမာ: `Shape of You` | `ထားခဲ့` | `Doublej`\n\n"
    "🙏 Bot ကို အသုံးပြုပေးတဲ့ တစ်ဦးတစ်ယောက်ချင်းစီကို အထူးကျေးဇူးတင်ပါတယ်!"
)

# ================= HANDLERS =================
@app.on_message(filters.command("start") & filters.private)
async def start_handler(client, message):
    record_activity(message.from_user.id, is_search=False)
    if message.from_user.id == OWNER_ID:
        await message.reply_text(WELCOME_TEXT, reply_markup=OWNER_KEYBOARD)
    else:
        await message.reply_text(WELCOME_TEXT)

@app.on_message(filters.private & ~filters.command(["start"]))
async def main_handler(client, message):
    global owner_broadcast_mode
    user_id = message.from_user.id
    text = message.text.strip() if message.text else ""

    # --- Owner Controls ---
    if user_id == OWNER_ID:
        if "User စာရင်း" in text:
            data = load_stats()
            today = data["daily_date"]
            all_ids = data["users"]
            non_owner_users = [u for u in all_ids if u != OWNER_ID]

            await message.reply_text(
                f"👥 **SHADOW X MUSIC ({today})**\n\n"
                f"- စုစုပေါင်း User (Owner မပါ): **{len(non_owner_users)}** ယောက်\n"
                f"- မှတ်တမ်းရှိ စုစုပေါင်း ID: **{len(all_ids)}** ခု\n"
                f"- ဒီနေ့ (၁ ရက်အတွင်း) အသုံးပြုမှု: **{data['daily_usage']}** ကြိမ်\n"
                f"- ဒီနေ့ အသုံးပြုခဲ့တဲ့ User: **{len(data['daily_users'])}** ယောက်\n"
                f"- စုစုပေါင်း ရှာဖွေမှု: **{data['total_searches']}** ကြိမ်"
            )
            return

        elif "User တွေဆီ စာပို့ရန်" in text:
            owner_broadcast_mode = True
            await message.reply_text(
                "📢 Broadcast Mode ဖွင့်လိုက်ပါပြီ။\n"
                "User အားလုံးဆီ ပို့ချင်တဲ့ စာ/ပုံ/ဖိုင် ကို ပို့လိုက်ပါ။\n"
                "(ပြီးရင် `✅ ပြီးပါပြီ` ကို နှိပ်ပါ)"
            )
            return

        elif "ပြီးပါပြီ" in text:
            owner_broadcast_mode = False
            await message.reply_text("✅ Broadcast Mode ပိတ်လိုက်ပါပြီ။")
            return

        elif "ပိတ်ရန်" in text:
            owner_broadcast_mode = False
            await message.reply_text("❌ Keyboard ပိတ်လိုက်ပါပြီ။ ပြန်ဖွင့်ရန် `/start` နှိပ်ပါ။", reply_markup=ReplyKeyboardRemove())
            return

        elif owner_broadcast_mode:
            data = load_stats()
            targets = [u for u in data["users"] if u != OWNER_ID]
            sent, failed = 0, 0
            status = await message.reply_text(f"📤 User {len(targets)} ယောက်ဆီ ပို့နေပါတယ်...")
            for uid in targets:
                try:
                    await message.copy(uid)
                    sent += 1
                    await asyncio.sleep(0.05)
                except Exception:
                    failed += 1
            await status.edit_text(f"✅ ပို့ပြီးပါပြီ!\n• အောင်မြင်: {sent}\n• မအောင်မြင်: {failed}")
            return

    # --- Music & Story Search ---
    if not text:
        return

    record_activity(user_id, is_search=True)
    status_msg = await message.reply_text(f"🔍 **{text}** ကို ရှာဖွေပြီး ဒေါင်းလုဒ်ဆွဲနေပါတယ်...")
    file_prefix = f"{DOWNLOAD_DIR}/{user_id}_{message.id}"

    filename = None
    try:
        filename, title, duration, performer = await asyncio.to_thread(
            download_audio_no_cookie, text, file_prefix
        )

        size_mb = os.path.getsize(filename) / (1024 * 1024)
        if size_mb > MAX_FILE_SIZE_MB:
            await status_msg.edit_text(f"⚠️ ဖိုင်ဆိုဒ် ({size_mb:.1f} MB) ဖြစ်နေလို့ 300MB ကန့်သတ်ချက်ကျော်နေပါတယ်။")
            return

        await status_msg.edit_text(f"📤 Chat ထဲသို့ ပို့နေပါတယ်... ({size_mb:.1f} MB)")

        await message.reply_audio(
            audio=filename,
            title=title,
            performer=performer,
            duration=duration,
            caption=f"🎵 **{title}**\n🎧 SHADOW X MUSIC"
        )
        await status_msg.delete()

    except Exception as e:
        await status_msg.edit_text(f"⚠️ ရှာမတွေ့ပါ (သို့) Server ခေတ္တအခက်အခဲရှိနေပါသည်။\n\n`{str(e)[:200]}`")
    finally:
        if filename and os.path.exists(filename):
            try:
                os.remove(filename)
            except Exception:
                pass

if __name__ == "__main__":
    threading.Thread(target=run_web, daemon=True).start()
    print("SHADOW X MUSIC Bot Started!")
    app.run()
