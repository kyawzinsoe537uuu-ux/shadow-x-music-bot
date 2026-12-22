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
USERS_FILE = "users.json"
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

# ================= USER MANAGEMENT =================
def load_users():
    if os.path.exists(USERS_FILE):
        try:
            with open(USERS_FILE, "r", encoding="utf-8") as f:
                return set(json.load(f))
        except Exception:
            return set()
    return set()

def save_user(user_id):
    users = load_users()
    if user_id not in users:
        users.add(user_id)
        with open(USERS_FILE, "w", encoding="utf-8") as f:
            json.dump(list(users), f)

def get_cookie_file():
    for path in ["cookies.txt", "/etc/secrets/cookies.txt"]:
        if os.path.exists(path):
            return path
    return None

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
    save_user(message.from_user.id)
    if message.from_user.id == OWNER_ID:
        await message.reply_text(WELCOME_TEXT, reply_markup=OWNER_KEYBOARD)
    else:
        await message.reply_text(WELCOME_TEXT)

@app.on_message(filters.private & ~filters.command(["start"]))
async def main_handler(client, message):
    global owner_broadcast_mode
    user_id = message.from_user.id
    save_user(user_id)
    text = message.text.strip() if message.text else ""

    # --- Owner Controls ---
    if user_id == OWNER_ID:
        if text == "👥 User စာရင်း":
            users = load_users()
            today = datetime.now().strftime("%Y-%m-%d")
            await message.reply_text(
                f"👥 **SHADOW X MUSIC ({today})**\n\n"
                f"စုစုပေါင်း User (Owner အပါ): **{len(users)}** ယောက်"
            )
            return

        elif text == "📢 User တွေဆီ စာပို့ရန်":
            owner_broadcast_mode = True
            await message.reply_text(
                "📢 Broadcast Mode ဖွင့်လိုက်ပါပြီ။\n"
                "User အားလုံးဆီ ပို့ချင်တဲ့ စာ/ပုံ/ဖိုင် ကို ပို့လိုက်ပါ။\n"
                "(ပြီးရင် `✅ ပြီးပါပြီ` ကို နှိပ်ပါ)"
            )
            return

        elif text == "✅ ပြီးပါပြီ":
            owner_broadcast_mode = False
            await message.reply_text("✅ Broadcast Mode ပိတ်လိုက်ပါပြီ။")
            return

        elif text == "❌ ပိတ်ရန်":
            owner_broadcast_mode = False
            await message.reply_text("❌ Keyboard ပိတ်လိုက်ပါပြီ။ ပြန်ဖွင့်ရန် `/start` နှိပ်ပါ။", reply_markup=ReplyKeyboardRemove())
            return

        elif owner_broadcast_mode:
            users = load_users()
            sent, failed = 0, 0
            status = await message.reply_text(f"📤 User {len(users)} ယောက်ဆီ ပို့နေပါတယ်...")
            for uid in users:
                if uid == OWNER_ID:
                    continue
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

    status_msg = await message.reply_text(f"🔍 **{text}** ကို ရှာဖွေပြီး ဒေါင်းလုဒ်ဆွဲနေပါတယ်...")
    file_prefix = f"{DOWNLOAD_DIR}/{user_id}_{message.id}"

    ydl_opts = {
        'format': 'bestaudio[ext=m4a]/bestaudio/best',
        'outtmpl': f'{file_prefix}.%(ext)s',
        'noplaylist': True,
        'quiet': True,
        'no_warnings': True,
        'default_search': 'ytsearch1',
    }

    cookie_file = get_cookie_file()
    if cookie_file:
        ydl_opts['cookiefile'] = cookie_file

    def download_audio():
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(text, download=True)
            if 'entries' in info:
                if not info['entries']:
                    return None, None, 0, None
                info = info['entries'][0]
            fname = ydl.prepare_filename(info)
            return fname, info.get('title', text), int(info.get('duration') or 0), info.get('uploader', 'SHADOW X')

    filename = None
    try:
        filename, title, duration, performer = await asyncio.to_thread(download_audio)
        if not filename or not os.path.exists(filename):
            await status_msg.edit_text("❌ ရှာမတွေ့ပါဘူး။ နာမည်ပြောင်းပြီး ပြန်ရှာကြည့်ပါ။")
            return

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
            caption=f"🎵 **{title}**\n🎧 @SHADOW X MUSIC"
        )
        await status_msg.delete()

    except Exception as e:
        await status_msg.edit_text(f"⚠️ ရှာမတွေ့ပါ (သို့) YouTube Server ခေတ္တပိတ်နေပါသည်။\n\n`{str(e)[:200]}`")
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
