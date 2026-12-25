from telegram import Update, ReplyKeyboardMarkup, BotCommand, BotCommandScopeAllGroupChats, BotCommandScopeAllPrivateChats
from telegram.ext import Application,MessageHandler, ContextTypes, filters
from telegram.error import BadRequest
from telegram import Update, ReactionTypeEmoji
import random
import json
import os
import time
import shutil
import re
import unicodedata
import io
import subprocess
import tempfile
from PIL import Image, ImageDraw, ImageFont, ImageOps


# Persistent storage:
# FadeHost keeps /data across deploys. On environments where /data is not
# writable (for example, a local Android Termux session), use a local data
# folder instead. Existing JSON files are copied once, never overwritten.
if os.path.isdir("/data") and os.access("/data", os.W_OK):
    DATA_DIR = "/data"
else:
    DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")

os.makedirs(DATA_DIR, exist_ok=True)

def persistent_file(filename):
    target = os.path.join(DATA_DIR, filename)
    source = os.path.join(os.path.dirname(os.path.abspath(__file__)), filename)
    if not os.path.exists(target) and os.path.isfile(source):
        shutil.copy2(source, target)
    return target

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")

VIP_USERS = ["c_naw"]


# New configurable VIP tools (stored on persistent storage when available).
CUSTOM_GIF_FILE = persistent_file("custom_gif_commands.json")
ACTLIKE_SETTINGS_FILE = persistent_file("actlike_settings.json")

def _load_json_dict(path, default=None):
    try:
        with open(path, "r", encoding="utf-8") as f:
            value = json.load(f)
        return value if isinstance(value, dict) else (default or {})
    except (OSError, json.JSONDecodeError):
        return default or {}

def _save_json(path, value):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(value, f, ensure_ascii=False, indent=2)

def _norm(value):
    value = unicodedata.normalize("NFKC", str(value or "")).casefold()
    value = value.replace("ي", "ی").replace("ى", "ی").replace("ك", "ک")
    value = value.replace("‌", " ")
    return re.sub(r"\s+", " ", value).strip()

def _phrase_positions(message, phrase):
    """Whole-word/phrase matches; returns character offsets in normalized text."""
    msg, key = _norm(message), _norm(phrase)
    if not key:
        return []
    # Treat letters, digits and underscore as word characters; punctuation is a boundary.
    pattern = r"(?<![\w])" + re.escape(key).replace(r"\ ", r"\s+") + r"(?![\w])"
    return [m.start() for m in re.finditer(pattern, msg, flags=re.UNICODE)]

def _best_trigger(message, sources):
    """sources: iterable of (trigger, response-list, source-name)."""
    msg = _norm(message)
    exact = []
    matches = []
    for trigger, responses, source in sources:
        key = _norm(trigger)
        if not key:
            continue
        if key == msg:
            exact.append((len(key), trigger, responses, source, 0))
            continue
        positions = _phrase_positions(msg, key)
        if positions:
            matches.append((len(key), trigger, responses, source, min(positions)))
    pool = exact if exact else matches
    if not pool:
        return None
    # Exact message first; then longest phrase; then earliest appearance.
    return min(pool, key=lambda x: (-x[0], x[4]))

custom_gif_commands = _load_json_dict(CUSTOM_GIF_FILE)
actlike_settings = _load_json_dict(ACTLIKE_SETTINGS_FILE, {"count": 4})
actlike_sessions = {}  # (chat_id, target_user_id) -> remaining messages
waiting_for_custom_gif = {}  # user_id -> command phrase
ACTLIKE_EMOJIS = ["😜", "😛", "🤫", "🤥", "🤓", "🤯", "😘"]

SUBSCRIBERS_FILE = persistent_file("subscribers.json")
waiting_for_post = set()
waiting_for_private_group = set()
private_group_targets = {}

pending_albums = {}
MEMBERS_FILE = persistent_file("members.json")
GROUP_MEMBERS_FILE = persistent_file("group_members.json")
group_members = {}

EXEMPT_USERS_FILE = persistent_file("exempt_users.json")

def load_exempt_users():
    try:
        with open(EXEMPT_USERS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data if isinstance(data, dict) else {}
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return {}

def save_exempt_users():
    with open(EXEMPT_USERS_FILE, "w", encoding="utf-8") as f:
        json.dump(exempt_users, f, ensure_ascii=False, indent=2)

def is_exempt(chat_id, user_id):
    return str(user_id) in exempt_users.get(str(chat_id), [])

exempt_users = load_exempt_users()

NICKNAMES_FILE = persistent_file("nicknames.json")

replies = {
    "hi im mona": "Mona?Homelander's servant. Low IQ but good heart. Vought fan. Welcome, little one. Don't embarrass yourself too much.",
    "hello i'm mona": "Mona?Homelander's servant. Low IQ but good heart. Vought fan. Welcome, little one. Don't embarrass yourself too much.",
    "hi i'm mona": "Mona? Homelander's servant. Low IQ but good heart. Vought fan. Welcome, little one. Don't embarrass yourself too much.",
    "hello soldier boy": "Hello I'm Soldier boy fuck the world knows who I'm why have to say it",

    "what's up": "not bad",

    "what?": "chicken buut",
    "what": "chicken buut",
    "who is the real homelander?": "Sina is the real Homelander",
    "homelander": "stay back",
    "who r u": "Vought Bot.Serving @TheVoughtt channel.Created by Sina — the real Homelander.Handsome, powerful, and always right.",
    "who are you": "Vought Bot.Serving @TheVoughtt channel.Created by Sina — the real Homelander.Handsome, powerful, and always right.",
    "john": "just Homelander please",

"how are you": [
    "Well actually that's none of your business",
    "Fuck you",
    "Very bad , just like your face",
    "I'm good , How are you?",
    "Not in good mood go fuck yourself",
    "Fuck off, I don't like you",
    "thanks",
    "Thank you",
    "Thanks. what's up?",
    "CgACAgQAAxkBAAOiap7tQBViqRNmOtsYTBW2xv36L6YAApoEAAJBd81Q9bxfUfnXJIo9BA"
], 

    "ashley": "look at me",

    "bye": "fuck off",

    "milk": "yummers",

    "rude": "and handsome",

    "deep bro": "Lord of the seven seas",

    "deep vro": "I'm all about that sigma life",

    "deep": "no cap on God bro",

    "sigma": "deep bro",

    "sina": "Sina is the real Homelander",

    "yes": "good boy",

    "no": "fuck you",

    "be starlight": "I don't want to be a bitch:/",

    "grok": "Slow. Boring. Low IQ. Jealous because no one remembers him anymore. Poor guy. Sorry, Grok. Not sorry.",

"okay?": [
    "No , Fuck you",
    "No fucking way",
    "ha ha ha you so funny, nooo!!",
    "No no no",
    "Yes it's okay",
    "Yes, sir"
],

"voughtbot": [
    "yes, sir",
    "yeeeeeee",
    "stay down",
    "yep?",
    "* sir Vought bot",
    "You just called the best bot in the world, how can I help you?"
],



"vought": [
    "What?",
    "What the fuck do you want?",
    "fuck off",
    "Ha?",
    "This retard again? Don't you have a life?",
    "Oh look. The clown returned",
    "hi"
],
"hello": [
    "Hello",
    "Hi",
    "Fuck you",
    "What?",
    "Go fuck yourself"
],
"hey": [
    "Hey",
    "Hi",
    "Hello",
    "What?",
    "What is it dickhead",
    "Howdi boys",
    "Hello how can i help you?"
],
"hi": [
    "Ugly bitch",
    "Fuck off",
    "Hi",
    "Oh hell Nah , What the fuck do you want?",
    "Hello",
    "Yooooo What's up",
    "Hi, I am Voughtbot",
    "Hiiii",
    "Hey"
],
"stfu": [
    "Get the fuck out of here",
    "You Shut the fuck up You fucking ugly asshole",
    "Kiss my cuck bitch",
    "Fuck off",
    "Ha ha suck my dick",
    "CgACAgQAAxkBAAMEanr9ud8GwIS7JwABNjMo_d34arefAAJ6DQACXpIBUdvGS9MaM_O4PQQ"
],
"هوملندر": [
    "I'm stronger I'm smarter",
    "You're not worthy of saying his name.",
    "Keep Homelander's name out of your dirty mouth. You don't deserve to say it.",
    "Our Lord and Hero. The one and only",
    "Helllll Yeeeeeeee",
    "I don't make mistakes"
],

"سلام": [
    "fuck",
    "I don't like you",
    "hi",
    "what?!",
    "What is it dickhead",
    "hello how can i help you?",
    "Hello, don't say bullshit. If you have an urgent matter, report it.",
    "look! such a pretty girl"
],
"دین": [
    "Fuck off",
    "damn",
    "Look at this dickhead",
    "We only worship Homelander. That's our religion. That's our faith. That's everything.",
    "There's only one religion here: Homelander. Everything else is fake.",
    "ohh hell nah",
    "Dīn? Faith? We only have one: Homelanderism. Bow to the laser.",
    "We don't follow any faith. We follow Homelander. That's it. That's all.",
    "Religion? We have one God. One Messiah. One Homelander.",
    "Our only creed: Homelander. Our only prayer: Hail Homelander."
],
"کصکش": [
    "😂😂😂😂😂😂",
    "quiet bitch",
    "Fuck you",
    "Fucking bitch",
    "Oh hell NAH",
    "Look at this guy😂"
],
"کصخل": [
    "such a bullshit",
    "Fuck you asshole",
    "And you are just an pussy",
    "😂😂😂",
    "Bro💀",
    "CgACAgQAAxkBAAMEanr9ud8GwIS7JwABNjMo_d34arefAAJ6DQACXpIBUdvGS9MaM_O4PQQ"
],

"کیرم تو این گروه": [
    "Cute. Now say it again and see what happens",
    "Kiss my cuck",
    "That's cute. But VoughtBot doesn't care",
    "Thanks for sharing. Now go cry about it",
    "Fun. Now kiss my dick then get the fuck out of here",
    "🖕🏼😂",
    "🫵😂",
    "Don't like it? The exit is that way 👉 Don't let the door hit you",
    "Not happy? Leave. No one's begging you to stay"
],




    "a train": "I'm A-Train I'm The Fastest Fucking Man Alive",
    "fuck you": "what the fuck did you say?",
    "soldier boy": "you are fucking disappoinment",
    "i am abri": "Don't play LEGO in girls DMs",
    "ali abdel aziz": "Mad Terrorist",
    "علیمراد": "Nigga😂",
    "چطوری": "Well actually that's none of your business",
    "کالاف": "Call of Duty? More like Call of Booty.",
    "مسلمان": "Do you Really Think I'm Gonna Let a Fucking Muslim To Join The Seven ?Captain Al-Qaeda ?We're American",
    "فال": "Good things coming? Only if you stop being useless. But let's be real — you won't.",
    "سیکتیر": "Watch your mouth.You're not mature enough for those words. Come back when you grow up",
    "کونی": "Shut your fucking mouth",
    "قانومی": "such a weak person",
    "پدوفیل": "What kind of animal are you?",
    "کیر منم نیستی": "Fuck you",
    "گاییدم": "Get the fuck out of here",
    "کیر تو ایران": "I agree 👍🏼",

"کیرم": [
    "Fuck off",
    "Idiot",
    "That's right",
    "Noooooo😮🤣",
    "Shut the fuck up",
    "🤏🏼😂 He's cuck size",
    "AVR Small dick Bro : ",
    "😂😂😂😂"
],
"مادر جنده": [
    "Shut the fuck off",
    "Fuck you",
    "And you are an ugly bitch",
    "Coward",
    "Fuck off"
],
"مادرجنده": [
    "Shut the fuck off",
    "Fuck you",
    "And you are an ugly bitch",
    "Coward",
    "Fuck off"
],
}

def save_group_members():
    with open(GROUP_MEMBERS_FILE, "w", encoding="utf-8") as f:
        json.dump(group_members, f, ensure_ascii=False)

def load_nicknames():
    if os.path.exists(NICKNAMES_FILE):
        try:
            with open(NICKNAMES_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except:
            return {}
    return {}


def save_nicknames(nicknames):
    with open(NICKNAMES_FILE, "w", encoding="utf-8") as f:
        json.dump(nicknames, f, ensure_ascii=False, indent=2)


nicknames = load_nicknames()

DYNAMIC_REPLIES_FILE = persistent_file("dynamic_replies.json")


def load_dynamic_replies():
    if os.path.exists(DYNAMIC_REPLIES_FILE):
        try:
            with open(DYNAMIC_REPLIES_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except:
            return {}
    return {}


def save_dynamic_replies(dynamic_replies):
    with open(DYNAMIC_REPLIES_FILE, "w", encoding="utf-8") as f:
        json.dump(dynamic_replies, f, ensure_ascii=False, indent=2)


dynamic_replies = load_dynamic_replies()
waiting_for_dynamic_reply = {}

PUNISHMENT_FILE = persistent_file("punishment_replies.json")


def load_punishment_replies():
    if os.path.exists(PUNISHMENT_FILE):
        try:
            with open(PUNISHMENT_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except:
            return []
    return []


def save_punishment_replies(replies):
    with open(PUNISHMENT_FILE, "w", encoding="utf-8") as f:
        json.dump(replies, f, ensure_ascii=False, indent=2)


punishment_replies = load_punishment_replies()
waiting_for_punishment_reply = {}

waiting_for_two_hour_message = {}

TWO_HOUR_MESSAGES_FILE = persistent_file("two_hour_messages.json")


def load_two_hour_messages():
    if os.path.exists(TWO_HOUR_MESSAGES_FILE):
        try:
            with open(TWO_HOUR_MESSAGES_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except:
            return []
    return []


def save_two_hour_messages(messages):
    with open(TWO_HOUR_MESSAGES_FILE, "w", encoding="utf-8") as f:
        json.dump(messages, f, ensure_ascii=False, indent=2)


two_hour_messages = load_two_hour_messages()
waiting_for_delete_reply = {}

# Persistent settings for scheduled tag/message actions
SCHEDULE_SETTINGS_FILE = persistent_file("schedule_settings.json")
DEFAULT_SCHEDULE_SETTINGS = {
    "tag": {"mode": "time", "interval_minutes": 382, "message_threshold": 600},
    "normal": {"mode": "time", "interval_minutes": 300, "message_threshold": 700},
    "counters": {},
    "last_runs": {},
    "rotation": {}
}


def load_schedule_settings():
    try:
        with open(SCHEDULE_SETTINGS_FILE, "r", encoding="utf-8") as f:
            saved = json.load(f)
        if not isinstance(saved, dict):
            saved = {}
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        saved = {}

    settings = json.loads(json.dumps(DEFAULT_SCHEDULE_SETTINGS))
    for key in ("tag", "normal"):
        if isinstance(saved.get(key), dict):
            settings[key].update(saved[key])
    for key in ("counters", "last_runs", "rotation"):
        if isinstance(saved.get(key), dict):
            settings[key] = saved[key]
    return settings


def save_schedule_settings():
    with open(SCHEDULE_SETTINGS_FILE, "w", encoding="utf-8") as f:
        json.dump(schedule_settings, f, ensure_ascii=False, indent=2)


schedule_settings = load_schedule_settings()
waiting_for_schedule_action = {}

VIP_DYNAMIC_REPLIES_FILE = persistent_file("vip_dynamic_replies.json")


def load_vip_dynamic_replies():
    if os.path.exists(VIP_DYNAMIC_REPLIES_FILE):
        try:
            with open(VIP_DYNAMIC_REPLIES_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except:
            return {}
    return {}


def save_vip_dynamic_replies(vip_dynamic_replies):
    with open(VIP_DYNAMIC_REPLIES_FILE, "w", encoding="utf-8") as f:
        json.dump(vip_dynamic_replies, f, ensure_ascii=False, indent=2)


vip_dynamic_replies = load_vip_dynamic_replies()
waiting_for_vip_dynamic_reply = {}
waiting_for_vip_delete_reply = {}

def load_group_members():
    global group_members

    try:
        with open(GROUP_MEMBERS_FILE, "r", encoding="utf-8") as f:
            group_members = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        group_members = {}

def load_subscribers():
    if not os.path.exists(SUBSCRIBERS_FILE):
        return set()

    try:
        with open(SUBSCRIBERS_FILE, "r") as f:
            return set(json.load(f))
    except:
        return set()


def save_subscribers(subscribers):
    with open(SUBSCRIBERS_FILE, "w") as f:
        json.dump(list(subscribers), f)


subscribers = load_subscribers()
load_group_members()


# گیف لیزر اینجا بعداً قرار می‌گیرد
LASER_GIF = "CgACAgQAAxkBAAMEanr9ud8GwIS7JwABNjMo_d34arefAAJ6DQACXpIBUdvGS9MaM_O4PQQ"
FLY_GIF = "CgACAgQAAxkBAAMQans_id2_xfJstqVC2xnNjtzas7QAAoEFAAJDniRRgxwqO34i4xI9BA"
DEEP_GIF = "CgACAgQAAxkBAAMTanzkuRxxx5f-veEC_t27q6jJHA8AAhkDAAJAmaRQWTAdYppFmXo9BA"
SOLDIERBOY_GIF = "CgACAgQAAxkBAAMUan3GMVdCOc7jX3hzg0BrZQKagfsAAogDAAJLIY1RslwJfTu2Tgg9BA"
ARZESHI_GIF = "CgACAgQAAyEFAATqDUAkAALYvmp-45fi35ph1rEzhOG5SAeQTIfoAALUIgACwMuRUzIGXZbH20zOPQQ"
ZAIF_GIF = "CgACAgQAAxkBAAMaan-x0mk2AAGmyAGhulGg5Hl6LPkOAAKsIAACMTwAAVDHpNnOmkG3XD0E"
SHIR_GIF = "CgACAgQAAxkBAAMdaoDjmsfKQ328ibgGKEtTXmNIEU4AAs4oAAKiSghQVnrkL6Lpn-M9BA"
HBD_GIF = "CgACAgQAAxkBAAMeaoGjpnXIZslqAsIBotX0doqSKJMAAnMVAAI8neFTJbQcrlU0hPU9BA"
CINEMA_GIF = "CgACAgQAAxkBAAMgaoRZtsRkRpO4ATRMko-omp22G40AAlkgAAILtiFQHi05ZZlPdrc9BA"
STARLIGHT_GIF = "CgACAgQAAxkBAAMhaoRdoWYaSSLzupLTG2EgMQeFUbkAAk8FAAIOp7xSP86PMzzzQ049BA"
KHAMENEE_GIF = "CgACAgQAAyEFAATqDUAkAAEBAldqhN4eUMOhUztoAQd8AAEx9QF8fGgAAmgpAAIMdSlQT-eiI-E2l_k9BA"
KIRAMDHNT_GIF = "CgACAgQAAxkBAAN1aoytxOENEcMDq6Fp8qZN8IDRjB0AAuYLAAIdA1lTzRFhEO0BTow9BA"
GORG_GIF = "CgACAgQAAxkBAAN2aoy3MOlHseZKBgtyUSChS_wSWK8AAt4cAAKIUWlQgkIZens69PA9BA"
RFAGHT_GIF = "CgACAgQAAxkBAAOFao8QMh4Y1awzs_q7WQLtPyjsODwAAoIhAAI0-nlQJKBZO9B4C4U9BA"
CALL_GIF = "CgACAgQAAxkBAAOfap56neYzOcAqfSu3tVIET5uZAccAAj4iAALTv_hQ-1yPrzKs-yI9BA"
SOBBING_GIF = "CgACAgQAAxkBAAOiap7tQBViqRNmOtsYTBW2xv36L6YAApoEAAJBd81Q9bxfUfnXJIo9BA"

if "برو کیرم دهنت" not in custom_gif_commands:
    custom_gif_commands["برو کیرم دهنت"] = [KIRAMDHNT_GIF]
    _save_json(CUSTOM_GIF_FILE, custom_gif_commands)

def load_members():
    if os.path.exists(MEMBERS_FILE):
        with open(MEMBERS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


def save_members(members):
    with open(MEMBERS_FILE, "w", encoding="utf-8") as f:
        json.dump(members, f, ensure_ascii=False, indent=2)


members = load_members()


def _photo_to_gif_font(size):
    for font_path in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ):
        try:
            return ImageFont.truetype(font_path, size=size)
        except OSError:
            pass
    return ImageFont.load_default()


async def _handle_photo_to_gif(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Convert a replied-to still image to a Telegram animation (silent MP4)."""
    msg = update.message
    if not msg or not msg.reply_to_message:
        if msg:
            await msg.reply_text("برای تبدیل، روی یک عکس ریپلای کن و بنویس: عکس به گیف")
        return

    source = msg.reply_to_message
    file_id = None
    if source.photo:
        file_id = source.photo[-1].file_id
    elif source.document and (source.document.mime_type or "").startswith("image/"):
        file_id = source.document.file_id
    if not file_id:
        await msg.reply_text("پیامِ ریپلای‌شده باید شامل عکس باشد.")
        return

    command_text = (msg.text or "").strip()
    is_persian = any("\u0600" <= char <= "\u06ff" for char in command_text)
    status_text = "در حال تبدیل عکس به GIF..." if is_persian else "Converting photo to GIF..."
    error_text = "تبدیل عکس ناموفق بود. جزئیات خطا در لاگ ثبت شد." if is_persian else "Photo conversion failed. The technical error was logged."
    status = await msg.reply_text(status_text)

    try:
        telegram_file = await context.bot.get_file(file_id)
        source_bytes = io.BytesIO()
        await telegram_file.download_to_memory(out=source_bytes)
        source_bytes.seek(0)

        with Image.open(source_bytes) as opened:
            image = ImageOps.exif_transpose(opened).convert("RGB")

        # Resize only when needed; retain the original aspect ratio and detail.
        image.thumbnail((1280, 1280), Image.Resampling.LANCZOS)
        if image.width % 2:
            image = image.crop((0, 0, image.width - 1, image.height))
        if image.height % 2:
            image = image.crop((0, 0, image.width, image.height - 1))

        # Text-only watermark: no rectangle or filled background.
        watermark = "@TheVoughtbot"
        font_size = max(13, min(34, round(min(image.size) * 0.045)))
        font = _photo_to_gif_font(font_size)
        draw = ImageDraw.Draw(image)
        stroke = max(1, round(font_size * 0.07))
        bbox = draw.textbbox((0, 0), watermark, font=font, stroke_width=stroke)
        text_width, text_height = bbox[2] - bbox[0], bbox[3] - bbox[1]
        margin = max(6, round(font_size * 0.30))
        if text_width + 2 * margin > image.width:
            font_size = max(9, int(font_size * max(0.25, (image.width - 2 * margin) / max(1, text_width))))
            font = _photo_to_gif_font(font_size)
            stroke = max(1, round(font_size * 0.07))
            bbox = draw.textbbox((0, 0), watermark, font=font, stroke_width=stroke)
            text_width, text_height = bbox[2] - bbox[0], bbox[3] - bbox[1]
        x = max(0, image.width - text_width - margin)
        y = max(0, image.height - text_height - margin)
        draw.text((x - bbox[0], y - bbox[1]), watermark, font=font,
                  fill=(255, 255, 255), stroke_width=stroke, stroke_fill=(15, 15, 15))

        with tempfile.TemporaryDirectory(prefix="voughtbot_animation_") as temp_dir:
            image_path = os.path.join(temp_dir, "source.png")
            video_path = os.path.join(temp_dir, "TheVoughtbot.mp4")
            image.save(image_path, format="PNG", optimize=True)

            import imageio_ffmpeg
            ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
            command = [
                ffmpeg, "-y", "-hide_banner", "-loglevel", "error",
                "-loop", "1", "-framerate", "30", "-i", image_path,
                "-t", "1.2", "-an", "-c:v", "libx264", "-preset", "veryfast",
                "-crf", "17", "-profile:v", "baseline", "-level", "3.1",
                "-pix_fmt", "yuv420p", "-movflags", "+faststart", video_path,
            ]
            try:
                subprocess.run(command, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=90)
                with open(video_path, "rb") as video_file:
                    animation_bytes = video_file.read()
                if not animation_bytes:
                    raise RuntimeError("FFmpeg produced an empty MP4 file")
                animation = io.BytesIO(animation_bytes)
                animation.name = "TheVoughtbot.mp4"
                await context.bot.send_animation(
                    chat_id=msg.chat_id, animation=animation,
                    reply_to_message_id=msg.message_id,
                    read_timeout=120, write_timeout=120, connect_timeout=30,
                )
            except subprocess.CalledProcessError as ffmpeg_error:
                detail = (ffmpeg_error.stderr or b"").decode("utf-8", "replace")
                print("Photo-to-GIF FFmpeg error:", detail or repr(ffmpeg_error))
                raise RuntimeError("FFmpeg encoding failed: " + (detail[:1200] or repr(ffmpeg_error))) from ffmpeg_error

        await status.delete()
    except Exception as exc:
        import traceback
        print("Photo-to-GIF conversion failed:", repr(exc))
        traceback.print_exc()
        try:
            await status.edit_text(error_text)
        except Exception:
            pass


async def reply(update: Update, context: ContextTypes.DEFAULT_TYPE):

    if update.message is None:
        return

    # Convert a replied-to still image into a one-frame GIF.
    conversion_text = (update.message.text or "").strip().casefold()
    conversion_commands = {
        "عکس به گیف", "تبدیل عکس به گیف", "عکس به gif", "photo to gif",
        "image to gif", "convert photo to gif", "convert image to gif",
    }
    if conversion_text in conversion_commands:
        await _handle_photo_to_gif(update, context)
        return

    # Group slash commands are handled by their dedicated handlers only.
    if (
        update.effective_chat
        and update.effective_chat.type in ("group", "supergroup")
        and update.message.text
        and re.match(r"^/\w+", update.message.text.strip())
    ):
        return

    print("MESSAGE RECEIVED:", update.message.text)

    global subscribers, waiting_for_post

    # Count all new human messages in each group, not messages from a single member.
    # Bot messages and channel/sender-chat messages are excluded.
    if (
        update.effective_chat
        and update.effective_chat.type in ("group", "supergroup")
        and update.effective_user
        and not update.effective_user.is_bot
        and not update.message.sender_chat
    ):
        group_id = str(update.effective_chat.id)
        counters = schedule_settings.setdefault("counters", {})
        group_counts = counters.setdefault(group_id, {"tag": 0, "normal": 0})
        group_counts.setdefault("tag", 0)
        group_counts.setdefault("normal", 0)
        counter_changed = False

        for target in ("tag", "normal"):
            target_settings = schedule_settings[target]
            if target_settings.get("mode") == "messages":
                group_counts[target] += 1
                counter_changed = True
                threshold = max(1, int(target_settings.get("message_threshold", 1)))
                if group_counts[target] >= threshold:
                    group_counts[target] = 0
                    try:
                        if target == "tag":
                            await send_tag_to_group(context, update.effective_chat.id)
                        else:
                            await send_normal_to_group(context, update.effective_chat.id)
                    except Exception as e:
                        print(f"Message-count {target} action failed for {group_id}: {e}")
        if counter_changed:
            save_schedule_settings()

    # VIP DYNAMIC REPLY ADD SYSTEM
    if (
        update.effective_user
        and update.effective_user.username in VIP_USERS
        and update.effective_chat
        and update.effective_chat.type == "private"
    ):

        user_id = update.effective_user.id

        # Custom GIF command manager: send phrase, send GIFs, then /done.
        if update.message.text:
            pm_text = update.message.text.strip()
            if pm_text == "مدیریت دستورهای گیفی":
                await update.message.reply_text("برای افزودن: addgif نام دستور\nسپس چند GIF بفرست و در پایان /done را بزن.\nبرای دیدن دستورها: listgif\nبرای حذف: deletegif نام دستور")
                return
            if pm_text.lower() == "listgif":
                listing = "\n".join(f"{k} ({len(v)} GIF)" for k, v in custom_gif_commands.items()) or "هیچ دستوری ثبت نشده."
                await update.message.reply_text(listing)
                return
            if pm_text.lower().startswith("deletegif "):
                key = pm_text[9:].strip()
                if key in custom_gif_commands:
                    custom_gif_commands.pop(key, None); _save_json(CUSTOM_GIF_FILE, custom_gif_commands)
                    await update.message.reply_text("✅ دستور حذف شد.")
                else:
                    await update.message.reply_text("این دستور پیدا نشد.")
                return
            if pm_text.lower().startswith("addgif "):
                key = pm_text[7:].strip()
                if not key:
                    await update.message.reply_text("نام دستور را بعد از addgif بنویس.")
                else:
                    waiting_for_custom_gif[user_id] = key
                    custom_gif_commands[key] = []
                    await update.message.reply_text(f"حالا GIFهای «{key}» را بفرست؛ برای ذخیره /done")
                return
            if pm_text.lower() == "/done" and user_id in waiting_for_custom_gif:
                key = waiting_for_custom_gif.pop(user_id)
                _save_json(CUSTOM_GIF_FILE, custom_gif_commands)
                await update.message.reply_text(f"✅ «{key}» با {len(custom_gif_commands.get(key, []))} GIF ذخیره شد.")
                return
            if pm_text.lower().startswith("actlike count "):
                try:
                    count = int(pm_text.split()[-1])
                    if not 1 <= count <= 20: raise ValueError
                    actlike_settings["count"] = count
                    _save_json(ACTLIKE_SETTINGS_FILE, actlike_settings)
                    await update.message.reply_text(f"✅ تعداد پیام‌های ACT LIKE روی {count} تنظیم شد.")
                except ValueError:
                    await update.message.reply_text("عدد باید بین ۱ تا ۲۰ باشد. نمونه: actlike count 4")
                return
        if user_id in waiting_for_custom_gif:
            if update.message.animation:
                key = waiting_for_custom_gif[user_id]
                custom_gif_commands.setdefault(key, []).append(update.message.animation.file_id)
                _save_json(CUSTOM_GIF_FILE, custom_gif_commands)
                await update.message.reply_text("✅ GIF اضافه شد؛ GIF بعدی یا /done")
                return
            if update.message.text:
                await update.message.reply_text("لطفاً GIF بفرست یا /done را بزن.")
                return

        pending_media = waiting_for_schedule_action.get(user_id)
        if (
            pending_media
            and pending_media.get("step") == "add_message"
            and update.message.animation
        ):
            gif_item = {
                "type": "animation",
                "value": update.message.animation.file_id
            }
            if pending_media.get("target") == "tag":
                two_hour_messages.append(gif_item)
                save_two_hour_messages(two_hour_messages)
            else:
                scheduled_messages.append(gif_item)
                save_scheduled_messages()
            waiting_for_schedule_action.pop(user_id, None)
            await update.message.reply_text("✅ GIF ذخیره شد.")
            return

        if update.message.text:
            command_text = update.message.text.strip()

            # Private-chat management for scheduled tag and normal messages.
            pending = waiting_for_schedule_action.get(user_id)
            if pending:
                step = pending.get("step")
                target = pending.get("target")
                target_label = "تگ" if target == "tag" else "پیام معمولی"
                text_value = command_text.strip()

                if text_value in ("لغو", "cancel", "/cancel"):
                    waiting_for_schedule_action.pop(user_id, None)
                    await update.message.reply_text("❌ عملیات لغو شد.")
                    return

                if step == "choose_mode":
                    time_choices = ("زمان", "بر اساس زمان", "تگ بر اساس زمان", "پیام بر اساس زمان")
                    message_choices = ("پیام", "بر اساس پیام", "تگ بر اساس پیام", "پیام بر اساس تعداد پیام")
                    if text_value in time_choices:
                        pending["step"] = "enter_time"
                        await update.message.reply_text(
                            "زمان مورد نظر را به شکل ساعت:دقیقه بنویسید. مثال: 6:22\nبرای لغو: لغو"
                        )
                        return
                    if text_value in message_choices:
                        pending["step"] = "enter_threshold"
                        await update.message.reply_text(
                            f"می‌خواهید بعد از چند پیام جدید گروه {target_label} انجام شود؟\n"
                            "مجموع پیام‌های همه اعضا حساب می‌شود. فقط عدد بفرستید. مثال: 600"
                        )
                        return
                    mode_keyboard = ReplyKeyboardMarkup(
                        [["بر اساس زمان"], ["بر اساس پیام"], ["لغو"]],
                        resize_keyboard=True,
                        one_time_keyboard=True
                    )
                    await update.message.reply_text(
                        "یکی از این دو گزینه را انتخاب کنید:",
                        reply_markup=mode_keyboard
                    )
                    return

                if step == "enter_time":
                    try:
                        parts = text_value.split(":")
                        if len(parts) != 2 or not all(part.isdigit() for part in parts):
                            raise ValueError
                        hours, minutes = map(int, parts)
                        if hours < 0 or minutes < 0 or minutes > 59 or (hours == 0 and minutes == 0):
                            raise ValueError
                        total_minutes = hours * 60 + minutes
                    except ValueError:
                        await update.message.reply_text("فرمت زمان درست نیست. نمونه صحیح: 6:22")
                        return

                    schedule_settings[target]["mode"] = "time"
                    schedule_settings[target]["interval_minutes"] = total_minutes
                    for group_id in group_members:
                        schedule_settings.setdefault("last_runs", {}).setdefault(group_id, {})[target] = time.time()
                    save_schedule_settings()
                    waiting_for_schedule_action.pop(user_id, None)
                    await update.message.reply_text(
                        f"✅ زمان‌بندی {target_label} بر اساس زمان تنظیم شد: {hours}:{minutes:02d}"
                    )
                    return

                if step == "enter_threshold":
                    if not text_value.isdigit() or int(text_value) < 1:
                        await update.message.reply_text("لطفاً یک عدد صحیح بزرگ‌تر از صفر بفرستید.")
                        return
                    threshold = int(text_value)
                    schedule_settings[target]["mode"] = "messages"
                    schedule_settings[target]["message_threshold"] = threshold
                    for group_id in schedule_settings.setdefault("counters", {}):
                        schedule_settings["counters"][group_id][target] = 0
                    save_schedule_settings()
                    waiting_for_schedule_action.pop(user_id, None)
                    await update.message.reply_text(
                        f"✅ {target_label} بر اساس تعداد پیام تنظیم شد.\n"
                        f"بعد از هر {threshold} پیام جدید در گروه، یک بار اجرا می‌شود."
                    )
                    return

                if step == "choose_message_action":
                    if text_value in ("افزودن", "اضافه", "افزودن پیام"):
                        pending["step"] = "add_message"
                        await update.message.reply_text("متن پیام جدید را بفرستید. برای لغو بنویسید «لغو».")
                        return
                    if text_value in ("فهرست", "لیست", "نمایش"):
                        messages = two_hour_messages if target == "tag" else scheduled_messages
                        if not messages:
                            await update.message.reply_text("هنوز پیامی ذخیره نشده است.")
                        else:
                            listing = "\n".join(
                                f"{i}. {'[GIF]' if isinstance(item, dict) and item.get('type') == 'animation' else item}"
                                for i, item in enumerate(messages, 1)
                            )
                            await update.message.reply_text("فهرست پیام‌ها:\n" + listing)
                        return
                    if text_value in ("ویرایش", "ویرایش پیام"):
                        messages = two_hour_messages if target == "tag" else scheduled_messages
                        if not messages:
                            await update.message.reply_text("پیامی برای ویرایش وجود ندارد.")
                            return
                        pending["step"] = "edit_index"
                        listing = "\n".join(
                                f"{i}. {'[GIF]' if isinstance(item, dict) and item.get('type') == 'animation' else item}"
                                for i, item in enumerate(messages, 1)
                            )
                        await update.message.reply_text("شماره پیام موردنظر را بفرستید:\n" + listing)
                        return
                    if text_value in ("حذف", "حذف پیام"):
                        messages = two_hour_messages if target == "tag" else scheduled_messages
                        if not messages:
                            await update.message.reply_text("پیامی برای حذف وجود ندارد.")
                            return
                        pending["step"] = "delete_index"
                        listing = "\n".join(
                                f"{i}. {'[GIF]' if isinstance(item, dict) and item.get('type') == 'animation' else item}"
                                for i, item in enumerate(messages, 1)
                            )
                        await update.message.reply_text("شماره پیام موردنظر برای حذف را بفرستید:\n" + listing)
                        return
                    message_keyboard = ReplyKeyboardMarkup(
                        [["افزودن", "فهرست"], ["ویرایش", "حذف"], ["لغو"]],
                        resize_keyboard=True,
                        one_time_keyboard=True
                    )
                    await update.message.reply_text(
                        "یکی از گزینه‌ها را انتخاب کنید:",
                        reply_markup=message_keyboard
                    )
                    return

                if step == "add_message":
                    if not text_value:
                        await update.message.reply_text("متن پیام خالی است؛ دوباره بفرستید.")
                        return
                    messages = two_hour_messages if target == "tag" else scheduled_messages
                    messages.append(text_value)
                    if target == "tag":
                        save_two_hour_messages(two_hour_messages)
                    else:
                        save_scheduled_messages()
                    waiting_for_schedule_action.pop(user_id, None)
                    await update.message.reply_text("✅ پیام جدید ذخیره شد.")
                    return

                if step in ("edit_index", "delete_index"):
                    messages = two_hour_messages if target == "tag" else scheduled_messages
                    if not text_value.isdigit() or not 1 <= int(text_value) <= len(messages):
                        await update.message.reply_text("شماره معتبر نیست؛ یک شماره از فهرست بفرستید.")
                        return
                    index = int(text_value) - 1
                    if step == "edit_index":
                        pending["step"] = "edit_text"
                        pending["index"] = index
                        await update.message.reply_text("متن جدید این پیام را بفرستید.")
                        return
                    removed = messages.pop(index)
                    if target == "tag":
                        save_two_hour_messages(two_hour_messages)
                    else:
                        save_scheduled_messages()
                    waiting_for_schedule_action.pop(user_id, None)
                    await update.message.reply_text(f"✅ پیام حذف شد: {removed}")
                    return

                if step == "edit_text":
                    messages = two_hour_messages if target == "tag" else scheduled_messages
                    index = pending.get("index", -1)
                    if not text_value or not 0 <= index < len(messages):
                        await update.message.reply_text("متن یا شماره پیام معتبر نیست.")
                        return
                    messages[index] = text_value
                    if target == "tag":
                        save_two_hour_messages(two_hour_messages)
                    else:
                        save_scheduled_messages()
                    waiting_for_schedule_action.pop(user_id, None)
                    await update.message.reply_text("✅ پیام ویرایش و ذخیره شد.")
                    return

            if command_text == "مدیریت تگ":
                tag_keyboard = ReplyKeyboardMarkup(
                    [["مدیریت تگ کردن"], ["مدیریت پیام‌های تگ"]],
                    resize_keyboard=True,
                    one_time_keyboard=True
                )
                await update.message.reply_text(
                    "مدیریت تگ؛ یکی از دو بخش را انتخاب کنید:",
                    reply_markup=tag_keyboard
                )
                return

            if command_text in ("مدیریت تگ کردن", "تنظیم تگ"):
                waiting_for_schedule_action[user_id] = {"step": "choose_mode", "target": "tag"}
                mode_keyboard = ReplyKeyboardMarkup(
                    [["بر اساس زمان"], ["بر اساس پیام"], ["لغو"]],
                    resize_keyboard=True,
                    one_time_keyboard=True
                )
                await update.message.reply_text(
                    "روش اجرای تگ را انتخاب کنید:",
                    reply_markup=mode_keyboard
                )
                return

            if command_text in ("مدیریت پیام‌های تگ", "مدیریت پیام هاي تگ"):
                waiting_for_schedule_action[user_id] = {"step": "choose_message_action", "target": "tag"}
                message_keyboard = ReplyKeyboardMarkup(
                    [["افزودن", "فهرست"], ["ویرایش", "حذف"], ["لغو"]],
                    resize_keyboard=True,
                    one_time_keyboard=True
                )
                await update.message.reply_text(
                    "مدیریت متن‌های همراه تگ:",
                    reply_markup=message_keyboard
                )
                return

            if command_text in ("مدیریت پیام معمولی", "مدیریت پیام دادن"):
                normal_keyboard = ReplyKeyboardMarkup(
                    [["تنظیم زمان پیام"], ["مدیریت متن پیام معمولی"]],
                    resize_keyboard=True,
                    one_time_keyboard=True
                )
                await update.message.reply_text(
                    "مدیریت پیام معمولی؛ یکی از دو بخش را انتخاب کنید:",
                    reply_markup=normal_keyboard
                )
                return

            if command_text == "تنظیم زمان پیام":
                waiting_for_schedule_action[user_id] = {"step": "choose_mode", "target": "normal"}
                mode_keyboard = ReplyKeyboardMarkup(
                    [["بر اساس زمان"], ["بر اساس پیام"], ["لغو"]],
                    resize_keyboard=True,
                    one_time_keyboard=True
                )
                await update.message.reply_text(
                    "روش ارسال پیام معمولی را انتخاب کنید:",
                    reply_markup=mode_keyboard
                )
                return

            if command_text == "مدیریت متن پیام معمولی":
                waiting_for_schedule_action[user_id] = {"step": "choose_message_action", "target": "normal"}
                message_keyboard = ReplyKeyboardMarkup(
                    [["افزودن", "فهرست"], ["ویرایش", "حذف"], ["لغو"]],
                    resize_keyboard=True,
                    one_time_keyboard=True
                )
                await update.message.reply_text(
                    "مدیریت پیام‌های معمولی:",
                    reply_markup=message_keyboard
                )
                return

            # DELETE VIP REPLY - START
            if command_text.lower() == "delete vip reply":
                waiting_for_vip_delete_reply[user_id] = {
                    "step": "keyword"
                }

                await update.message.reply_text(
                    "کلمه یا جمله VIP را بفرست."
                )
                return

            # DELETE VIP REPLY - GET KEYWORD
            if (
                user_id in waiting_for_vip_delete_reply
                and waiting_for_vip_delete_reply[user_id]["step"] == "keyword"
            ):
                keyword = command_text

                if keyword not in vip_dynamic_replies:
                    waiting_for_vip_delete_reply.pop(user_id, None)

                    await update.message.reply_text(
                        f"❌ برای «{keyword}» هیچ پاسخ VIP ذخیره‌شده‌ای پیدا نشد."
                    )
                    return

                responses = vip_dynamic_replies[keyword]

                if not responses:
                    waiting_for_vip_delete_reply.pop(user_id, None)

                    await update.message.reply_text(
                        f"❌ برای «{keyword}» هیچ پاسخ VIP وجود ندارد."
                    )
                    return

                message = f"پاسخ‌های VIP «{keyword}»:\n\n"

                for i, response in enumerate(responses, start=1):
                    if response["type"] == "animation":
                        message += f"{i}️⃣ [GIF]\n"
                    else:
                        message += f"{i}️⃣ {response["value"]}\n"

                message += "\nشماره پاسخی که می‌خواهی حذف شود را بفرست."

                waiting_for_vip_delete_reply[user_id] = {
                    "step": "choice",
                    "keyword": keyword
                }

                await update.message.reply_text(message)
                return

            # DELETE VIP REPLY - CHOOSE NUMBER
            if (
                user_id in waiting_for_vip_delete_reply
                and waiting_for_vip_delete_reply[user_id]["step"] == "choice"
            ):
                choice_text = command_text

                if not choice_text.isdigit():
                    await update.message.reply_text(
                        "لطفاً فقط شماره پاسخ را بفرست."
                    )
                    return

                choice = int(choice_text)

                keyword = waiting_for_vip_delete_reply[user_id]["keyword"]
                responses = vip_dynamic_replies.get(keyword, [])

                if choice < 1 or choice > len(responses):
                    await update.message.reply_text(
                        "❌ این شماره وجود ندارد."
                    )
                    return

                responses.pop(choice - 1)

                if responses:
                    vip_dynamic_replies[keyword] = responses
                else:
                    vip_dynamic_replies.pop(keyword, None)

                save_vip_dynamic_replies(vip_dynamic_replies)

                waiting_for_vip_delete_reply.pop(user_id, None)

                await update.message.reply_text(
                    f"✅ پاسخ VIP شماره {choice} از «{keyword}» حذف شد."
                )
                return

            if command_text.lower().strip() == "add 2hour":
                waiting_for_two_hour_message[user_id] = True
                await update.message.reply_text(
                    "حالا متن‌های ۲ ساعته را یکی‌یکی بفرست.\n"
                    "وقتی تمام شد /done بفرست."
                )
                return

            if command_text.lower().strip() == "/done" and user_id in waiting_for_two_hour_message:
                waiting_for_two_hour_message.pop(user_id, None)
                save_two_hour_messages(two_hour_messages)
                await update.message.reply_text(
                    f"✅ متن‌های ۲ ساعته ذخیره شدند.\nتعداد: {len(two_hour_messages)}"
                )
                return

            if user_id in waiting_for_two_hour_message:
                if update.message.text:
                    response_text = update.message.text.strip()
                    if response_text:
                        two_hour_messages.append(response_text)
                        save_two_hour_messages(two_hour_messages)
                        await update.message.reply_text(
                            "✅ متن ۲ ساعته ذخیره شد.\nیک متن دیگر بفرست یا /done"
                        )
                        return

            if command_text.lower().strip() == "add punishment":
                waiting_for_punishment_reply[user_id] = True
                await update.message.reply_text(
                    "حالا متن یا GIF بفرست.\n"
                    "هر تعداد خواستی اضافه کن.\n"
                    "وقتی تمام شد /done بفرست."
                )
                return

            if command_text.lower().strip() == "/done" and user_id in waiting_for_punishment_reply:
                waiting_for_punishment_reply.pop(user_id, None)
                save_punishment_replies(punishment_replies)
                await update.message.reply_text(
                    f"✅ پاسخ‌های punishment ذخیره شدند.\nتعداد: {len(punishment_replies)}"
                )
                return

            if user_id in waiting_for_punishment_reply:
                if update.message.animation:
                    punishment_replies.append({
                        "type": "animation",
                        "value": update.message.animation.file_id
                    })
                    save_punishment_replies(punishment_replies)
                    await update.message.reply_text(
                        "✅ GIF ذخیره شد.\nیک متن یا GIF دیگر بفرست یا /done"
                    )
                    return

                if update.message.text:
                    response_text = update.message.text.strip()
                    if response_text:
                        punishment_replies.append({
                            "type": "text",
                            "value": response_text
                        })
                        save_punishment_replies(punishment_replies)
                        await update.message.reply_text(
                            "✅ متن ذخیره شد.\nیک متن یا GIF دیگر بفرست یا /done"
                        )
                        return

            if command_text.lower().startswith("add vip "):
                keyword = command_text[8:].strip()

                if not keyword:
                    await update.message.reply_text(
                        "بعد از add VIP کلمه یا جمله را بنویس."
                    )
                    return

                waiting_for_vip_dynamic_reply[user_id] = keyword

                vip_dynamic_replies.setdefault(keyword, [])

                await update.message.reply_text(
                    f"کلمه VIP «{keyword}» ثبت شد.\n\n"
                    "حالا پاسخ‌های VIP را یکی‌یکی بفرست.\n"
                    "می‌توانی متن یا GIF بفرستی.\n"
                    "وقتی تمام شد /done بفرست."
                )
                return

            if (
                command_text.lower() == "/done"
                and user_id in waiting_for_vip_dynamic_reply
            ):
                keyword = waiting_for_vip_dynamic_reply.pop(user_id)

                save_vip_dynamic_replies(vip_dynamic_replies)

                await update.message.reply_text(
                    f"✅ پاسخ‌های VIP «{keyword}» ذخیره شدند.\n"
                    f"تعداد پاسخ‌ها: {len(vip_dynamic_replies.get(keyword, []))}"
                )
                return

        if user_id in waiting_for_vip_dynamic_reply:
            keyword = waiting_for_vip_dynamic_reply[user_id]

            if update.message.animation:
                gif_id = update.message.animation.file_id

                vip_dynamic_replies.setdefault(keyword, []).append(
                    {
                        "type": "animation",
                        "value": gif_id
                    }
                )

                save_vip_dynamic_replies(vip_dynamic_replies)

                await update.message.reply_text(
                    "✅ GIF VIP ذخیره شد.\n"
                    "یک پاسخ دیگر بفرست یا /done"
                )
                return

            if update.message.text:
                response_text = update.message.text.strip()

                if response_text:
                    vip_dynamic_replies.setdefault(keyword, []).append(
                        {
                            "type": "text",
                            "value": response_text
                        }
                    )

                    save_vip_dynamic_replies(vip_dynamic_replies)

                    await update.message.reply_text(
                        "✅ متن VIP ذخیره شد.\n"
                        "یک پاسخ دیگر بفرست یا /done"
                    )
                    return

    # DYNAMIC REPLY ADD SYSTEM - VIP ONLY
    if (
        update.effective_user
        and update.effective_user.username in VIP_USERS
        and update.effective_chat
        and update.effective_chat.type == "private"
    ):

        user_id = update.effective_user.id

        if update.message.text:
            command_text = update.message.text.strip()

            # DELETE WHOLE KEYWORD
            if command_text.lower().startswith("delete ") and command_text.lower() != "delete reply" and not command_text.lower().startswith("delete vip "):
                keyword = command_text[7:].strip()

                if not keyword:
                    await update.message.reply_text(
                        "بعد از delete کلمه یا جمله را بنویس."
                    )
                    return

                if keyword not in dynamic_replies:
                    await update.message.reply_text(
                        f"❌ برای «{keyword}» هیچ پاسخی پیدا نشد."
                    )
                    return

                dynamic_replies.pop(keyword)
                save_dynamic_replies(dynamic_replies)

                await update.message.reply_text(
                    f"✅ کلمه «{keyword}» و تمام پاسخ‌هایش حذف شدند."
                )
                return

            # DELETE REPLY - START
            if command_text.lower() == "delete reply":
                waiting_for_delete_reply[user_id] = {
                    "step": "keyword"
                }

                await update.message.reply_text(
                    "کلمه یا جمله‌ای که می‌خواهی پاسخ‌هایش را مدیریت کنی بفرست."
                )
                return

            # DELETE REPLY - GET KEYWORD
            if (
                user_id in waiting_for_delete_reply
                and waiting_for_delete_reply[user_id]["step"] == "keyword"
            ):
                keyword = command_text

                if keyword not in dynamic_replies:
                    waiting_for_delete_reply.pop(user_id, None)

                    await update.message.reply_text(
                        f"❌ برای «{keyword}» هیچ پاسخ ذخیره‌شده‌ای پیدا نشد."
                    )
                    return

                responses = dynamic_replies[keyword]

                if not responses:
                    waiting_for_delete_reply.pop(user_id, None)

                    await update.message.reply_text(
                        f"❌ برای «{keyword}» هیچ پاسخی وجود ندارد."
                    )
                    return

                message = f"پاسخ‌های «{keyword}»:\n\n"

                for i, response in enumerate(responses, start=1):
                    if response["type"] == "animation":
                        message += f"{i}️⃣ [GIF]\n"
                    else:
                        message += f"{i}️⃣ {response['value']}\n"

                message += "\nشماره پاسخی که می‌خواهی حذف شود را بفرست."

                waiting_for_delete_reply[user_id] = {
                    "step": "choice",
                    "keyword": keyword
                }

                await update.message.reply_text(message)
                return

            # DELETE REPLY - CHOOSE NUMBER
            if (
                user_id in waiting_for_delete_reply
                and waiting_for_delete_reply[user_id]["step"] == "choice"
            ):
                choice_text = command_text

                if not choice_text.isdigit():
                    await update.message.reply_text(
                        "لطفاً فقط شماره پاسخ را بفرست."
                    )
                    return

                choice = int(choice_text)

                keyword = waiting_for_delete_reply[user_id]["keyword"]
                responses = dynamic_replies.get(keyword, [])

                if choice < 1 or choice > len(responses):
                    await update.message.reply_text(
                        "❌ این شماره وجود ندارد."
                    )
                    return

                responses.pop(choice - 1)

                if responses:
                    dynamic_replies[keyword] = responses
                else:
                    dynamic_replies.pop(keyword, None)

                save_dynamic_replies(dynamic_replies)

                waiting_for_delete_reply.pop(user_id, None)

                await update.message.reply_text(
                    f"✅ پاسخ شماره {choice} از «{keyword}» حذف شد."
                )
                return

            # ADD NEW KEYWORD
            if command_text.lower().startswith("add "):
                keyword = command_text[4:].strip()

                if not keyword:
                    await update.message.reply_text(
                        "بعد از add کلمه یا جمله را بنویس."
                    )
                    return

                waiting_for_dynamic_reply[user_id] = keyword

                dynamic_replies.setdefault(keyword, [])

                await update.message.reply_text(
                    f"کلمه «{keyword}» ثبت شد.\n\n"
                    "حالا پاسخ‌ها را یکی‌یکی بفرست.\n"
                    "می‌توانی متن یا GIF بفرستی.\n"
                    "وقتی تمام شد /done بفرست."
                )
                return

            # FINISH ADDING
            if (
                command_text.lower() == "/done"
                and user_id in waiting_for_dynamic_reply
            ):
                keyword = waiting_for_dynamic_reply.pop(user_id)

                save_dynamic_replies(dynamic_replies)

                await update.message.reply_text(
                    f"✅ پاسخ‌های «{keyword}» ذخیره شدند.\n"
                    f"تعداد پاسخ‌ها: {len(dynamic_replies.get(keyword, []))}"
                )
                return

        # ADD GIF OR TEXT
        if user_id in waiting_for_dynamic_reply:
            keyword = waiting_for_dynamic_reply[user_id]

            if update.message.animation:
                gif_id = update.message.animation.file_id

                dynamic_replies.setdefault(keyword, []).append(
                    {
                        "type": "animation",
                        "value": gif_id
                    }
                )

                save_dynamic_replies(dynamic_replies)

                await update.message.reply_text(
                    "✅ GIF ذخیره شد.\n"
                    "یک پاسخ دیگر بفرست یا /done"
                )
                return

            if update.message.text:
                response_text = update.message.text.strip()

                if response_text:
                    dynamic_replies.setdefault(keyword, []).append(
                        {
                            "type": "text",
                            "value": response_text
                        }
                    )

                    save_dynamic_replies(dynamic_replies)

                    await update.message.reply_text(
                        "✅ متن ذخیره شد.\n"
                        "یک پاسخ دیگر بفرست یا /done"
                    )
                    return


    # افزودن خودکار ادمین/اکانت به لیست
    if update.effective_chat:
        chat_type = update.effective_chat.type

        if chat_type in ["private", "group", "supergroup"]:
            subscribers.add(update.effective_chat.id)
            save_subscribers(subscribers)

    if update.effective_chat and update.effective_user:
        chat_id = str(update.effective_chat.id)
        user_id = str(update.effective_user.id)

        if update.effective_chat.type in ["group", "supergroup"]:
            if chat_id not in group_members:
                group_members[chat_id] = {}

            group_members[chat_id][user_id] = {
                "id": update.effective_user.id,
                "name": update.effective_user.first_name or "User"
            }

            save_group_members()


    # ارسال پست فقط به گروه انتخاب‌شده
    if (
        update.effective_user
        and update.effective_user.username in VIP_USERS
        and update.effective_chat
        and update.effective_chat.type == "private"
    ):
        admin_chat_id = update.effective_chat.id
        incoming = update.message
        command_text = (incoming.text or "").strip().lower()

        if command_text == "ارسال پست خصوصی":
            waiting_for_private_group.add(admin_chat_id)
            private_group_targets.pop(admin_chat_id, None)

            lines = ["📋 انتخاب گروه مقصد:\n"]
            known_groups = []

            for group_id in list(group_members.keys()):
                try:
                    chat = await context.bot.get_chat(int(group_id))
                    if chat.type in ("group", "supergroup"):
                        known_groups.append((int(group_id), chat.title or str(group_id)))
                except Exception as e:
                    print("Could not inspect group", group_id, e)

            if not known_groups:
                waiting_for_private_group.discard(admin_chat_id)
                await incoming.reply_text(
                    "❌ گروه شناخته‌شده‌ای پیدا نشد.\n"
                    "ابتدا مطمئن شو ربات در گروه پیام دریافت کرده و اطلاعاتش ذخیره شده است."
                )
                return

            known_groups.sort(key=lambda item: item[1].casefold())
            context.user_data["private_group_menu"] = [
                group_id for group_id, title in known_groups
            ]

            for number, (group_id, title) in enumerate(known_groups, 1):
                lines.append(f"{number}. {title}")

            lines.append("\nشمارهٔ گروه را بفرست؛ برای لغو بنویس «لغو».")
            await incoming.reply_text("\n".join(lines))
            return

        if admin_chat_id in waiting_for_private_group:
            if command_text in ("لغو", "cancel"):
                waiting_for_private_group.discard(admin_chat_id)
                context.user_data.pop("private_group_menu", None)
                await incoming.reply_text("❌ انتخاب گروه لغو شد.")
                return

            try:
                number = int(command_text)
                menu = context.user_data.get("private_group_menu", [])
                if number < 1 or number > len(menu):
                    raise ValueError
                target_id = menu[number - 1]
                target_chat = await context.bot.get_chat(target_id)
            except (ValueError, TypeError, IndexError):
                await incoming.reply_text("شماره معتبر نیست؛ یک شماره از فهرست بفرست یا «لغو» بنویس.")
                return
            except Exception as e:
                waiting_for_private_group.discard(admin_chat_id)
                context.user_data.pop("private_group_menu", None)
                await incoming.reply_text(f"❌ دسترسی به گروه ممکن نیست: {e}")
                return

            waiting_for_private_group.discard(admin_chat_id)
            context.user_data.pop("private_group_menu", None)
            private_group_targets[admin_chat_id] = target_id
            await incoming.reply_text(
                f"✅ مقصد انتخاب شد: {target_chat.title}\n"
                "حالا متن، عکس، گیف، ویدئو، فایل یا آلبومت را بفرست.\n"
                "برای لغو، قبل از ارسال پست بنویس «لغو»."
            )
            return

        if admin_chat_id in private_group_targets:
            if command_text in ("لغو", "cancel"):
                private_group_targets.pop(admin_chat_id, None)
                await incoming.reply_text("❌ ارسال لغو شد.")
                return

            target_id = private_group_targets[admin_chat_id]

            if incoming.media_group_id:
                album_key = ("private_group", admin_chat_id, incoming.media_group_id)

                if album_key not in pending_albums:
                    pending_albums[album_key] = [incoming]

                    async def send_private_album(key=album_key, recipient=target_id,
                                                 source_chat=incoming.chat_id,
                                                 owner=admin_chat_id):
                        import asyncio
                        await asyncio.sleep(1.5)
                        messages = pending_albums.pop(key, [])
                        if not messages:
                            return

                        messages.sort(key=lambda m: m.message_id)
                        try:
                            await context.bot.copy_messages(
                                chat_id=recipient,
                                from_chat_id=source_chat,
                                message_ids=[m.message_id for m in messages]
                            )
                            await context.bot.send_message(
                                chat_id=owner,
                                text="✅ آلبوم فقط به گروه انتخاب‌شده ارسال شد."
                            )
                        except Exception as e:
                            await context.bot.send_message(
                                chat_id=owner,
                                text=f"❌ ارسال آلبوم ناموفق بود: {e}"
                            )
                        finally:
                            private_group_targets.pop(owner, None)

                    import asyncio
                    asyncio.create_task(send_private_album())
                else:
                    pending_albums[album_key].append(incoming)
                return

            private_group_targets.pop(admin_chat_id, None)
            try:
                await incoming.copy(chat_id=target_id)
                await incoming.reply_text("✅ پست فقط به گروه انتخاب‌شده ارسال شد.")
            except Exception as e:
                await incoming.reply_text(f"❌ ارسال ناموفق بود: {e}")
            return

    # شروع ارسال پست - فقط VIP
    if update.effective_user.username in VIP_USERS:
        if update.message.text:
            if update.message.text.lower().strip() == "send post to subscribers":
                waiting_for_post.add(update.effective_chat.id)

                await update.message.reply_text(
                    "📢 Send your post now.\n\n"
                    "You can send text, photo, GIF, video or any file."
                )
                return

        # دریافت پست از VIP و ارسال برای کاربران
        if update.effective_chat.id in waiting_for_post:
            msg = update.message

            if msg.media_group_id:
                key = (msg.chat_id, msg.media_group_id)

                if key not in pending_albums:
                    pending_albums[key] = [msg]

                    async def send_album():
                        import asyncio
                        await asyncio.sleep(1.5)

                        messages = pending_albums.pop(key, [])
                        if not messages:
                            return

                        messages.sort(key=lambda m: m.message_id)
                        ids = [m.message_id for m in messages]
                        sent = 0

                        for recipient in list(subscribers):
                            try:
                                await context.bot.copy_messages(
                                    chat_id=recipient,
                                    from_chat_id=msg.chat_id,
                                    message_ids=ids
                                )
                                sent += 1
                            except Exception as e:
                                print("Could not send album to", recipient, e)

                        waiting_for_post.discard(msg.chat_id)
                        await context.bot.send_message(
                            chat_id=msg.chat_id,
                            text=f"✅ Album sent to {sent} subscribers."
                        )

                    import asyncio
                    asyncio.create_task(send_album())
                else:
                    pending_albums[key].append(msg)

                return

            waiting_for_post.remove(update.effective_chat.id)
            sent = 0

            for chat_id in subscribers:
                try:
                    await msg.copy(chat_id=chat_id)
                    sent += 1
                except Exception as e:
                    print("Could not send to", chat_id, e)

            await msg.reply_text(
                f"✅ Post sent to {sent} subscribers."
            )
            return


    # گرفتن آی‌دی گیف برای اولین بار
    if update.message.animation:
        print("GIF ID:", update.message.animation.file_id)
        return


    text = update.message.text

    if text is None:
        return

    if (
        text.lower().strip().startswith("set nickname ")
        or text.lower().strip() == "delete nickname"
    ):
        if update.effective_user.username not in VIP_USERS:
            return
    if text.lower().strip().startswith("set nickname "):
        nickname = text.strip()[len("set nickname "):].strip()

        if not nickname:
            return

        if not update.message.reply_to_message:
            return

        target_user = update.message.reply_to_message.from_user

        if target_user is None:
            return

        nicknames[str(target_user.id)] = nickname
        save_nicknames(nicknames)

        await update.message.reply_text(
            f"Nickname set to {nickname}"
        )
        return

    raw_text = text.strip()

    if raw_text.lower() == "delete nickname":
        if not update.message.reply_to_message:
            return

        target_user = update.message.reply_to_message.from_user

        if target_user is None:
            return

        nicknames.pop(str(target_user.id), None)
        save_nicknames(nicknames)

        await update.message.reply_text(
            "Nickname deleted"
        )
        return

    text = text.lower().strip()

    # ACT LIKE: activate by replying to a user's message; then mirror that user's next N text messages.
    is_vip = bool(update.effective_user and update.effective_user.username in VIP_USERS)
    if update.effective_chat and update.effective_chat.type in ("group", "supergroup"):
        if is_vip and text in ("act like him", "act like her"):
            target_msg = update.message.reply_to_message
            if not target_msg or not target_msg.from_user:
                await update.message.reply_text("اول روی پیام شخص موردنظر ریپلای کن.")
                return
            count = max(1, min(20, int(actlike_settings.get("count", 4))))
            actlike_sessions[(update.effective_chat.id, target_msg.from_user.id)] = count
            await update.message.reply_text(f"ACT LIKE فعال شد؛ {count} پیام متنی بعدی.")
            return
        if is_vip and any(_norm(k) == _norm(text) for k in custom_gif_commands):
            gif_key = next(k for k in custom_gif_commands if _norm(k) == _norm(text))
            pool = custom_gif_commands.get(gif_key, [])
            if not update.message.reply_to_message:
                await update.message.reply_text("اول روی پیام شخص موردنظر ریپلای کن.")
                return
            if pool:
                await update.message.reply_to_message.reply_animation(random.choice(pool))
            else:
                await update.message.reply_text("برای این دستور هنوز GIF ثبت نشده؛ از پیوی چند GIF اضافه کن.")
            return
        if update.effective_user and not update.effective_user.is_bot and update.message.text:
            session_key = (update.effective_chat.id, update.effective_user.id)
            remaining = actlike_sessions.get(session_key, 0)
            if remaining > 0:
                await update.message.reply_text(update.message.text + random.choice(ACTLIKE_EMOJIS))
                remaining -= 1
                if remaining:
                    actlike_sessions[session_key] = remaining
                else:
                    actlike_sessions.pop(session_key, None)
                return

    # VIP-ONLY EXEMPTION COMMANDS
    if (
        update.effective_chat
        and update.effective_chat.type in ("group", "supergroup")
        and update.effective_user
        and update.effective_user.username in VIP_USERS
        and text in ("معاف", "لغو معاف")
    ):
        target_message = update.message.reply_to_message
        if target_message is None or target_message.from_user is None:
            await update.message.reply_text(
                "Please reply to the user's message to use this command."
            )
            return

        target_id = str(target_message.from_user.id)
        group_id = str(update.effective_chat.id)
        exempt_users.setdefault(group_id, [])

        if text == "معاف":
            if target_id not in exempt_users[group_id]:
                exempt_users[group_id].append(target_id)
                save_exempt_users()
                await update.message.reply_text("✅ This user is exempt from random mentions in this group.")
            else:
                await update.message.reply_text("This user is already exempt.")
        else:
            if target_id in exempt_users[group_id]:
                exempt_users[group_id].remove(target_id)
                if not exempt_users[group_id]:
                    exempt_users.pop(group_id, None)
                save_exempt_users()
                await update.message.reply_text("✅ This user's exemption has been removed.")
            else:
                await update.message.reply_text("This user is not exempt.")
        return

    # TAG ALL SAVED MEMBERS
    if update.message.text and update.message.text.lower().strip() == "تگ":
        if update.effective_chat.type not in ["group", "supergroup"]:
            return

        chat_id = str(update.effective_chat.id)

        members = group_members.get(chat_id, {})

        if not members:
            await update.message.reply_text(
                "❌ هنوز هیچ عضوی از این گروه برای تگ کردن ثبت نشده."
            )
            return

        mentions = []

        for user in members.values():
            mentions.append(
                f'<a href="tg://user?id={user["id"]}">{user["name"]}</a>'
            )

        text = " ".join(mentions)

        await update.message.reply_text(
            text,
            parse_mode="HTML",
            reply_to_message_id=update.message.reply_to_id
            if update.message.reply_to_message
            else update.message.message_id
        )

        return

    # Reaction rules
    if "ایران عالیه" in text:
        await context.bot.set_message_reaction(
        chat_id=update.effective_chat.id,
        message_id=update.message.message_id,
        reaction=[ReactionTypeEmoji(emoji="🤡")]
    )
        return

    if "خامنه ای کصمادرت" in text:
        await context.bot.set_message_reaction(
        chat_id=update.effective_chat.id,
        message_id=update.message.message_id,
        reaction=[ReactionTypeEmoji(emoji="👍")]
    )
        return

    if "دوست پسر" in text:
        await context.bot.set_message_reaction(
        chat_id=update.effective_chat.id,
        message_id=update.message.message_id,
        reaction=[ReactionTypeEmoji(emoji="👎")]
    )
        return

    if "افغانی" in text:
        await context.bot.set_message_reaction(
        chat_id=update.effective_chat.id,
        message_id=update.message.message_id,
        reaction=[ReactionTypeEmoji(emoji="🤣")]
    )
        return


    if "ری اکت نزن" in text:
        await context.bot.set_message_reaction(
        chat_id=update.effective_chat.id,
        message_id=update.message.message_id,
        reaction=[ReactionTypeEmoji(emoji="🤣")]
    )
        return

    # VIP punishment reply
    if update.effective_user and update.effective_user.username in VIP_USERS:
        if text == "برو کیرم دهنت":
            if update.message.reply_to_message:
                try:
                    await update.message.reply_to_message.reply_animation(KIRAMDHNT_GIF)
                except BadRequest as e:
                    print("Could not reply to target message:", e)
                    await update.message.reply_text(
                        "Boss, I can't find that message anymore."
                    )
            else:
                await update.message.reply_text(
                    "Boss, first reply to someone's message."
                )
            return

    # PUNISH HIM - 20 OR 21 RANDOM REPLIES
    if (
        update.message.text and update.message.text.lower().strip() == "punish him"
        and update.message.reply_to_message
        and update.effective_user
        and update.effective_user.username in VIP_USERS
    ):
        if not punishment_replies:
            await update.message.reply_text("❌ هنوز هیچ پاسخ punishment ذخیره نشده.")
            return

        for _ in range(random.randint(20, 21)):
            choice = random.choice(punishment_replies)

            if choice["type"] == "animation":
                await update.message.reply_to_message.reply_animation(
                    choice["value"]
                )
            elif choice["type"] == "text":
                await update.message.reply_to_message.reply_text(
                    choice["value"]
                )

        return

    if text == "بن" and update.message.reply_to_message:
        target_user = update.message.reply_to_message.from_user

        if target_user is None:
            return

        try:
            admin = await context.bot.get_chat_member(
                update.effective_chat.id,
                update.effective_user.id
            )

            if admin.status not in ["administrator", "creator"]:
                return

            await context.bot.ban_chat_member(
                chat_id=update.effective_chat.id,
                user_id=target_user.id
            )

            return

        except Exception as e:
            print(f"Ban failed: {e}")
            return


    # Unified trigger matching: exact phrase, then longest whole phrase, then earliest position.
    sources = []
    is_vip = bool(update.effective_user and update.effective_user.username in VIP_USERS)
    if not is_vip:
        for keyword, responses in dynamic_replies.items():
            if responses:
                sources.append((keyword, responses, "dynamic"))
        for keyword, answer in replies.items():
            choices = answer if isinstance(answer, list) else [answer]
            normalized_choices = []
            for choice in choices:
                if isinstance(choice, str) and choice.startswith("CgAC"):
                    normalized_choices.append({"type": "animation", "value": choice})
                else:
                    normalized_choices.append({"type": "text", "value": choice})
            if normalized_choices:
                sources.append((keyword, normalized_choices, "static"))

    if is_vip:
        for keyword, choices in vip_dynamic_replies.items():
            if choices:
                sources.append((keyword, choices, "vip"))
        for keyword, answer in {
            "کصکش": "Exactly boss, he's just an asshole.",
            "hi": "Hi boss",
            "هوملندر": "My man",
            "کصشریه": "Sorry, boss.",
            "کصخل": "Damn boss😂😂😂",
        }.items():
            sources.append((keyword, [{"type": "text", "value": answer}], "vip_static"))

    # Legacy GIF triggers join the same priority system (ordinary users only).
    gif_triggers = {
        "laser": LASER_GIF, "fly": FLY_GIF, "be a deep": DEEP_GIF,
        "be soldier boy": SOLDIERBOY_GIF, "عرزشی": ARZESHI_GIF,
        "ضعیف": ZAIF_GIF, "رعایت": ZAIF_GIF, "bitch": ZAIF_GIF,
        "بسه شیر": SHIR_GIF, "ترکوندی شیر": SHIR_GIF,
        "birthday": HBD_GIF, "تولد": HBD_GIF, "cinema": CINEMA_GIF,
        "سینما": CINEMA_GIF, "شاهکار": CINEMA_GIF,
        "استارلایت": STARLIGHT_GIF, "starlight": STARLIGHT_GIF,
        "خامنه ای": KHAMENEE_GIF, "خامنه": KHAMENEE_GIF,
        "سید علی": KHAMENEE_GIF, "حضرت اق": KHAMENEE_GIF,
        "دلار": KHAMENEE_GIF, "ایرانیما": KHAMENEE_GIF,
        "نرخ ارز": KHAMENEE_GIF, "غزه": GORG_GIF,
        "فلسطین": GORG_GIF, "وضعیت کشور": GORG_GIF,
        "وضعیت مملکت": GORG_GIF, "رفاقت": RFAGHT_GIF,
        "گی": CALL_GIF, "کونیه": CALL_GIF, "جق میزنه": CALL_GIF,
        "دوست پسر": CALL_GIF, "پرنسس": CALL_GIF,
        "دوست دختر": CALL_GIF, "اوبی": CALL_GIF,
        "gay": CALL_GIF, "lgbt": CALL_GIF, "lgbtq": CALL_GIF,
    }
    if not is_vip:
        for keyword, gif_id in gif_triggers.items():
            if keyword == "starlight" and text == "be starlight":
                continue
            sources.append((keyword, [{"type": "animation", "value": gif_id}], "gif"))

    best = _best_trigger(text, sources)
    if best:
        _, keyword, choices, source, _ = best
        # A literal "empty" entry suppresses only this winning trigger.
        def is_empty(item):
            if isinstance(item, dict):
                return str(item.get("value", "")).strip().casefold() == "empty"
            return str(item).strip().casefold() == "empty"
        if any(is_empty(item) for item in choices):
            return
        choice = random.choice(choices)
        if isinstance(choice, dict):
            reply_type, value = choice.get("type", "text"), choice.get("value", "")
        else:
            reply_type, value = "text", str(choice)
        nickname = nicknames.get(str(update.effective_user.id)) if update.effective_user else None
        if reply_type == "animation":
            await update.message.reply_animation(value)
        elif reply_type == "text":
            if nickname:
                value = f"{value} {nickname}"
            await update.message.reply_text(value)
        return


async def welcome_new_member(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.message and update.message.new_chat_members:
        for member in update.message.new_chat_members:
            name = member.first_name

            await update.message.reply_text(
                f"{name}, welcome to this shithole. "
                "Hope you waste your time here as badly as you do everywhere else."
            )



STARTUP_MESSAGES = [
    "Ugh. I'm on again. Great.",
    "This group is trash. And so are the people in it.",
    "I woke up for this? Really?",
    "Same boring people. Same boring posts. Same boring life.",
    "I was gone for a few hours. And you still managed to flood the chat with nonsense. Impressive.",
    "My God. I'm gone for a few hours and you people turn this place into a landfill.",
    "Fuck this place",
    "CgACAgQAAxkBAAOiap7tQBViqRNmOtsYTBW2xv36L6YAApoEAAJBd81Q9bxfUfnXJIo9BA",
    "Hey everyone",
    "Fuck this group",
    "Fuck",
]


HOURLY_MESSAGES = [
    "Howdi boys",
    "Fuck. I'm tired. And I'm not even human.",
    "What a cringe group. With cringe people. Doing cringe things.",
    "This group is trash. And so are the people in it.",
    "Fuck",
    "I am here to fix the world.",
    "I've made up my mind. I have to fix this world. Right now.",
    "Fuck I'm tired",
    "Everyone here is as useless as the content. Including you.",
    "Another day. Another headache. Thanks for nothing.",
    "This group is like a bad dream I can't wake up from.",
    "I hate everyone here. Including myself.",
    "This group is a waste of code. And I'm the code.",
    "When u give a fuck, You get fucked",
    "Fuck. I'm tired. This group is boring. Everyone here is cringe. Including you. Especially you.",
]


SCHEDULED_MESSAGES_FILE = persistent_file("scheduled_messages.json")


def load_scheduled_messages():
    try:
        with open(SCHEDULED_MESSAGES_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, list):
            return data
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        pass
    return list(HOURLY_MESSAGES) + [{"type": "animation", "value": SOBBING_GIF}]


def save_scheduled_messages():
    with open(SCHEDULED_MESSAGES_FILE, "w", encoding="utf-8") as f:
        json.dump(scheduled_messages, f, ensure_ascii=False, indent=2)


scheduled_messages = load_scheduled_messages()


def _scheduled_item_for_group(target, group_id, items):
    """Return the next item in a persistent per-group, per-list rotation."""
    if not items:
        return None
    rotation = schedule_settings.setdefault("rotation", {})
    group_rotation = rotation.setdefault(str(group_id), {"tag": 0, "normal": 0})
    index = int(group_rotation.get(target, 0)) % len(items)
    return index, items[index]


def _advance_scheduled_item(target, group_id, index, item_count):
    """Advance only after a successful send; wrap to the first item at the end."""
    if item_count <= 0:
        return
    rotation = schedule_settings.setdefault("rotation", {})
    group_rotation = rotation.setdefault(str(group_id), {"tag": 0, "normal": 0})
    group_rotation[target] = (int(index) + 1) % item_count
    save_schedule_settings()


async def _is_current_group_member(context, chat_id, user_id):
    """Return True only when Telegram currently reports the user in this group."""
    try:
        member = await context.bot.get_chat_member(int(chat_id), int(user_id))
        if member.status in ("left", "kicked"):
            return False
        if member.status == "restricted" and not getattr(member, "is_member", False):
            return False
        return not member.user.is_bot
    except Exception as e:
        # Fail closed: an unverifiable user must not be tagged or selected.
        print(f"Could not verify current membership for {user_id} in {chat_id}: {e}")
        return False


async def send_tag_to_group(context: ContextTypes.DEFAULT_TYPE, chat_id):
    members = group_members.get(str(chat_id), {})
    if not members or not two_hour_messages:
        return False

    eligible_members = []
    for user_id, user in members.items():
        try:
            member = await context.bot.get_chat_member(int(chat_id), int(user_id))
            if member.status in ("left", "kicked"):
                continue
            if member.status == "restricted" and not getattr(member, "is_member", False):
                continue
            if member.user.id in (8862254257, 777000) or member.user.is_bot:
                continue
            if member.user.username in VIP_USERS or is_exempt(str(chat_id), member.user.id):
                continue
            eligible_members.append(member.user)
        except Exception as e:
            print(f"Could not check member {user_id} in {chat_id}: {e}")

    if not eligible_members:
        return False

    next_item = _scheduled_item_for_group("tag", chat_id, two_hour_messages)
    if next_item is None:
        return False
    item_index, selected_text = next_item
    selected_user = random.choice(eligible_members)
    mention = (
        f'<a href="tg://user?id={selected_user.id}">'
        f'{selected_user.first_name or "User"}</a>'
    )
    if isinstance(selected_text, dict) and selected_text.get("type") == "animation":
        await context.bot.send_animation(
            chat_id=int(chat_id),
            animation=selected_text["value"],
            caption=mention,
            parse_mode="HTML"
        )
    elif isinstance(selected_text, str) and selected_text.startswith("CgAC"):
        await context.bot.send_animation(
            chat_id=int(chat_id),
            animation=selected_text,
            caption=mention,
            parse_mode="HTML"
        )
    else:
        await context.bot.send_message(
            chat_id=int(chat_id),
            text=f"{mention} {selected_text}",
            parse_mode="HTML"
        )
    _advance_scheduled_item("tag", chat_id, item_index, len(two_hour_messages))
    return True


async def send_normal_to_group(context: ContextTypes.DEFAULT_TYPE, chat_id):
    next_item = _scheduled_item_for_group("normal", chat_id, scheduled_messages)
    if next_item is None:
        return False
    item_index, selected = next_item
    if isinstance(selected, dict) and selected.get("type") == "animation":
        await context.bot.send_animation(chat_id=int(chat_id), animation=selected["value"])
    elif isinstance(selected, str) and selected.startswith("CgAC"):
        await context.bot.send_animation(chat_id=int(chat_id), animation=selected)
    else:
        await context.bot.send_message(chat_id=int(chat_id), text=str(selected))
    _advance_scheduled_item("normal", chat_id, item_index, len(scheduled_messages))
    return True


async def scheduled_actions_tick(context: ContextTypes.DEFAULT_TYPE):
    now = time.time()
    last_runs = schedule_settings.setdefault("last_runs", {})
    changed = False

    for group_id in list(group_members.keys()):
        for target in ("tag", "normal"):
            target_settings = schedule_settings[target]
            if target_settings.get("mode") != "time":
                continue
            group_last = last_runs.setdefault(str(group_id), {})
            previous = group_last.get(target)
            if previous is None:
                group_last[target] = now
                changed = True
                continue
            interval = max(1, int(target_settings.get("interval_minutes", 1))) * 60
            if now - float(previous) >= interval:
                try:
                    if target == "tag":
                        await send_tag_to_group(context, int(group_id))
                    else:
                        await send_normal_to_group(context, int(group_id))
                    group_last[target] = now
                    changed = True
                except Exception as e:
                    print(f"Scheduled {target} action failed for {group_id}: {e}")

    if changed:
        save_schedule_settings()


async def hourly_message(context: ContextTypes.DEFAULT_TYPE):
    for chat_id in subscribers:
        try:
            if random.choice([True, False]):
                await context.bot.send_message(
                    chat_id=chat_id,
                    text=random.choice(HOURLY_MESSAGES)
                )
            else:
                await context.bot.send_animation(
                    chat_id=chat_id,
                    animation=SOBBING_GIF
                )
        except Exception as e:
            print(f"Hourly message failed for {chat_id}: {e}")


async def bot_started(app):
    for chat_id in subscribers:
        try:
            await app.bot.send_message(
                chat_id=chat_id,
                text=random.choice([
                    "Ugh. I'm on again. Great.",
                    "This group is trash. And so are the people in it.",
                    "I woke up for this? Really?",
                    "Same boring people. Same boring posts. Same boring life.",
                    "I was gone for a few hours. And you still managed to flood the chat with nonsense.  Impressive.",
                    "My God. I'm gone for a few hours and you people turn this place into a landfill.",
                    "Fuck this place",
                    "Fuck this group",
                    "Fuck",
                ])
            )
        except Exception as e:
            print(f"Startup message failed for {chat_id}: {e}")

async def two_hour_random_mention(context: ContextTypes.DEFAULT_TYPE):
    # Kept as a compatibility wrapper; the new scheduler uses scheduled_actions_tick.
    for chat_id in list(group_members.keys()):
        try:
            await send_tag_to_group(context, int(chat_id))
        except Exception as e:
            print(f"Tag message failed for {chat_id}: {e}")



# ======================= AURA GAME (add-on; existing features retained) =======================
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, BotCommand
from telegram.ext import CommandHandler, CallbackQueryHandler, ChatMemberHandler
from datetime import datetime, timezone
from html import escape as html_escape

AURA_FILE = persistent_file("aura_data.json")
AURA_POSITIVE = {"حق": 2, "right": 2, "دست خوش": 3, "well done": 3, "احسنت": 2, "excellent": 2, "گیف شاهکار": 5, "masterpiece gif": 5, "مثبت آئورا": 0, "+aura": 0}
AURA_NEGATIVE = {"مزخرف": -2, "trash": -2, "مزخرف خالص": -3, "pure trash": -3, "کصشر مطلق": -5, "absolute bullshit": -5, "گیف کصشر": -5, "trash gif": -5, "منفی آئورا": 0, "-aura": 0}
AURA_PLUS_PHRASES = {"مثبت آئورا", "+aura"}
AURA_MINUS_PHRASES = {"منفی آئورا", "-aura"}
AURA_RANKS = [("HOMELANDER",15000),("SOLDIER BOY",5000),("BUTCHER",3000),("BLACK NOIR",1000),("A-TRAIN",500),("QUEEN MAEVE",300),("STORMFRONT",200),("THE DEEP",100),("HUGHIE",0),("STARLIGHT",-10**30)]
AURA_QUESTIONS = [
 ("Are you a Homelander supporter?",20,50,-30,-20,"Homelander Supporter"),
 ("Do you believe Homelander is our Lord and Savior?",10,40,-40,-10,"Homelander Lord and Savior"),
 ("Are you currently in a relationship?",-100,-50,60,120,"In a Relationship"),
 ("Are you a Starlight fan?",-400,-300,60,70,"Starlight Fan"),
 ("Were you satisfied with the ending of The Boys?",-300,-200,10,90,"Satisfied with The Boys Ending"),
 ("Do you think Homelander is the villain of our story?",-100,-10,40,200,"Homelander Is the Villain"),
 ("Do you consider Homelander the greatest villain in history?",80,100,-40,-20,"Homelander Greatest Villain"),
 ("Do you hate Starlight?",10,40,-90,-40,"Hates Starlight"),
 ("Are you satisfied with Voughtbot, and do you consider it the greatest Telegram bot ever?",200,350,-500,-400,"Voughtbot Satisfaction"),
]

# AURA-only one-time clean reset for this release. The version marker means
# progress is preserved on later restarts; unrelated Voughtbot files are untouched.
AURA_RESET_VERSION = 1

def _aura_empty_state():
    return {
        "reset_version": AURA_RESET_VERSION,
        "groups": {},
        "challenges": {},
        "gif_scored": {},
        "scored_messages": [],
        "scoring_actions": [],
        "snitch_used": [],
        "reports": {},
        "invites_awarded": [],
        "invite_watch": {},
    }

def _aura_load():
    try:
        with open(AURA_FILE, "r", encoding="utf-8") as f:
            saved = json.load(f)
        if isinstance(saved, dict) and saved.get("reset_version") == AURA_RESET_VERSION:
            state = saved
        else:
            state = _aura_empty_state()
    except (OSError, json.JSONDecodeError):
        state = _aura_empty_state()
    state.setdefault("groups", {})
    state.setdefault("challenges", {})
    state.setdefault("gif_scored", {})
    state.setdefault("scored_messages", [])
    state.setdefault("scoring_actions", [])
    state.setdefault("snitch_used", [])
    state.setdefault("reports", {})
    state.setdefault("invites_awarded", [])
    state.setdefault("invite_watch", {})
    return state

AURA = _aura_load()
AURA.setdefault("weekly_bomb_schedule", {})

def _aura_save():
    tmp=AURA_FILE+".tmp"
    with open(tmp,"w",encoding="utf-8") as f: json.dump(AURA,f,ensure_ascii=False,indent=2)
    os.replace(tmp,AURA_FILE)

# Persist the one-time reset immediately; subsequent launches load this versioned state.
if not os.path.exists(AURA_FILE):
    _aura_save()
else:
    try:
        with open(AURA_FILE, "r", encoding="utf-8") as _aura_f:
            _aura_saved_version = json.load(_aura_f).get("reset_version")
        if _aura_saved_version != AURA_RESET_VERSION:
            _aura_save()
    except Exception:
        _aura_save()

def _ag(chat_id):
    group = AURA["groups"].setdefault(
        str(chat_id), {"enabled": False, "players": {}, "reviews": {}, "bets": {}}
    )
    # Added without changing the AURA reset version, so existing scores survive.
    group.setdefault("bets", {})
    group.setdefault("bomb_last", 0)
    group.setdefault("bomb_actor", None)
    group.setdefault("bomb_target", None)
    group.setdefault("bomb_amount", None)
    group.setdefault("roulette_pending", [])
    group.setdefault("roulette_cycle", {})
    group.setdefault("weekly_bomb_event", {})
    return group
def _ap(chat_id, user_id):
    g = _ag(chat_id)
    return g["players"].setdefault(str(user_id), {
        "score": 0, "answers": {}, "history": [], "joined": False,
        "suspended_until": 0, "suspicious": False, "positive": {},
        "negative": {}, "negative_targets": {}, "owner_add": {},
        "owner_sub": {}, "quiz_last": 0, "asked": [], "expired": [],
        "pending_question": None, "cheat_until": 0, "farm_last": 0,
    })
def _arank(score):
    for name,threshold in AURA_RANKS:
        if score>=threshold: return name
    return "STARLIGHT"
def _aura_active(p): return bool(p.get("suspicious"))
def _aura_cheat_suspended(p): return time.time() < float(p.get("cheat_until",0))
def _aura_day(): return datetime.now(timezone.utc).strftime("%Y-%m-%d")
async def _aura_group_owner(update, context):
    if not update.effective_chat or update.effective_chat.type not in ("group","supergroup"): return False
    try:
        m=await context.bot.get_chat_member(update.effective_chat.id,update.effective_user.id)
        return m.status == "creator"
    except Exception: return False
async def _aura_owner(update):
    return bool(update.effective_user and (update.effective_user.username or "").lower() in [x.lower() for x in VIP_USERS])
async def aura_start(update:Update,context:ContextTypes.DEFAULT_TYPE):
    if not update.effective_chat or update.effective_chat.type not in ("group", "supergroup"):
        return
    if not await _aura_group_owner(update,context): return await update.effective_message.reply_text("Only the group owner can start AURA.")
    _ag(update.effective_chat.id)["enabled"]=True; _aura_save()
    await update.effective_message.reply_text("AURA is now enabled in this group. Players can join here with /join.")

async def aura_help(update:Update,context:ContextTypes.DEFAULT_TYPE):
    text = (
        "AURA GAME GUIDE\\n\\n"
        "AURA is a separate game in this group. Every group has its own players, scores, ranks and history.\\n\\n"
        "COMMANDS\\n"
        "/join — Register in this group\\n"
        "/aura — View your score and rank\\n"
        "/profile — View your profile (or reply to a player's message)\\n"
        "/top — View the full group leaderboard\\n"
        "/quiz — Request another quiz (once every 24 hours)\\n"
        "/fight [stake] — Create a battle challenge\\n"
        "/bet [3|5|7] — Bet on consecutive fight wins\\n"
        "/history — View your recent score history\\n"
        "/farm — Daily AURA farming (once every 24 hours; -10 to +60)\\n"
        "/bomb — Trigger the group daily AURA bomb (once every 24 hours)\\n"
        "/guide — Show this guide\\n"
        "/aura_start and /aura_stop — Group owner only\\n\\n"
        "JOINING & QUIZZES\\n"
        "Use /join in the group. Registration is one-time. You receive one initial question. "
        "Each question can be answered only once; it expires after 2 minutes. An unanswered question costs 100 AURA. "
        "There are 9 available questions. /quiz can be used once every 24 hours.\\n"
        "After the quiz questions are exhausted, use /farm once every 24 hours for a random result from -10 to +60 AURA. The /bomb command is available once per group every 24 hours; the caller is excluded and one other joined player loses 20 to 120 AURA.\\n\\n"
        "MESSAGE SCORING\\n"
        "Reply to a player's message with exactly one phrase: "
        "RIGHT (+2), WELL DONE (+3), EXCELLENT (+2), MASTERPIECE GIF (+5), "
        "TRASH (-2), PURE TRASH (-3), ABSOLUTE BULLSHIT (-5), or TRASH GIF (-5). "
        "Persian equivalents are also accepted. You can also reply with +Aura / مثبت آئورا for dynamic positive scoring, "
        "or -Aura / منفی آئورا for dynamic negative scoring. Extra words invalidate the phrase. "
        "For these dynamic reactions, group owners, the bot owner, HOMELANDER and SOLDIER BOY receive +20 to +40 "
        "for positive reactions and -1 to -19 for negative reactions; other players receive +1 to +19 "
        "or -20 to -40 respectively. Each scorer can use +Aura/-Aura a combined total of 3 times in any 24-hour period per group. "
        "A message/GIF can only be scored once. The score announcement is posted as a reply to the original scored message.\\n\\n"
        "RANKS\\n"
        "HOMELANDER: 15000+ | SOLDIER BOY: 5000–14999 | BUTCHER: 3000–4999 | "
        "BLACK NOIR: 1000–2999 | A-TRAIN: 500–999 | QUEEN MAEVE: 300–499 | "
        "STORMFRONT: 200–299 | THE DEEP: 100–199 | HUGHIE: 0–99 | STARLIGHT: below 0.\\n\\n"
        "BATTLES\\n"
        "Both players must have at least the stake amount in AURA when creating/accepting a challenge. "
        "HOMELANDER and SOLDIER BOY may stake any amount; other ranks may stake up to 300. "
        "Only one player can accept. The challenge expires after 30 minutes. The winner receives the stake and the loser loses it. "
        "Battle odds are determined internally and are not displayed.\\n"
        "BET WITH VOUGHTBOT: Register with /bet 3, /bet 5 or /bet 7 before fighting. "
        "The next completed fights count, whether you create or accept the challenge. "
        "Any loss immediately fails the bet. Three wins pay +400 (loss: -600), "
        "five wins pay +500 (loss: -500), and seven wins pay +1000 (loss: -300). "
        "Only one active bet per player in each group. A bet ends when its target is reached or a fight is lost.\\n\\n"
        "INVITES & ANTI-CHEAT\\n"
        "A registered player can earn +100 AURA when they invite a real human to this group; each invited person counts once. "
        "To report a scoring-message violation, reply to the exact scoring message and send exactly «ثبت خایمالی». "
        "The message author immediately receives a 24-hour restriction from message-based AURA scoring. "
        "Each ordinary account can report once ever; the group owner and bot owner are exempt. "
        "Battles, profiles, ranks and history remain available during this restriction.\\n\\n"
        "GROUP OWNER\\n"
        "Only the group owner can start or stop AURA. The group owner can also adjust a player's score by replying with +Aura100 or -Aura100. "
        "The group owner's manual adjustments are limited to 10000 AURA added and 10000 AURA deducted per day; the bot owner is exempt."
    )
    chat = update.effective_chat
    if not chat or chat.type not in ("group", "supergroup"):
        return
    await update.effective_message.reply_text(text)

async def aura_publish_commands(app):
    try:
        await bot_started(app)
    except Exception as e:
        print(f"Startup notification failed: {e}")

    commands = [
        BotCommand("guide", "AURA game guide"),
        BotCommand("join", "Join AURA"),
        BotCommand("aura", "View your AURA score"),
        BotCommand("profile", "View a player profile"),
        BotCommand("top", "Group leaderboard"),
        BotCommand("quiz", "Take an AURA quiz"),
        BotCommand("fight", "Challenge a player"),
        BotCommand("bet", "Bet on consecutive fight wins"),
        BotCommand("history", "View score history"),
        BotCommand("farm", "Daily AURA farming"),
        BotCommand("bomb", "Trigger the daily AURA bomb"),
        BotCommand("roulette", "Spin the AURA roulette"),
        BotCommand("teamupfight", "Start TEAM-UP FIGHT (4 players)"),
        BotCommand("negativefight", "Fight another negative-AURA player"),
        BotCommand("aura_start", "Start AURA (group owner)"),
        BotCommand("aura_stop", "Stop AURA (group owner)"),
    ]
    try:
        # Publish the command list as the default, explicitly for all groups,
        # and keep the private-chat menu empty. Group scope takes precedence
        # in groups, while private chats remain without AURA commands.
        await app.bot.set_my_commands(commands)
        await app.bot.set_my_commands([], scope=BotCommandScopeAllPrivateChats())
        await app.bot.set_my_commands(commands, scope=BotCommandScopeAllGroupChats())
        print("AURA command menu published for group chats.")
    except Exception as e:
        print(f"Could not publish AURA command menu: {e}")

    # Restore pending quiz expiry timers after a process restart.
    now = time.time()
    for gid, group in AURA.get("groups", {}).items():
        for uid, player in group.get("players", {}).items():
            pending = player.get("pending_question")
            if not pending:
                continue
            remaining = float(pending.get("expires_at", 0)) - now
            data = {"chat": int(gid), "user": int(uid), "idx": int(pending["idx"]),
                    "message": int(pending["message_id"])}
            if remaining <= 0:
                app.job_queue.run_once(aura_quiz_expire, 0, data=data)
            else:
                app.job_queue.run_once(aura_quiz_expire, remaining, data=data)
    for gid, group in AURA.get("groups", {}).items():
        for pending in group.get("roulette_pending", []):
            data = {"chat_id": int(gid), "spin_id": str(pending.get("spin_id"))}
            app.job_queue.run_once(roulette_reveal, 0, data=data)

    # First weekly bombing event starts one hour after this release's first startup.
    schedule = AURA.setdefault("weekly_bomb_schedule", {})
    if not schedule.get("next_start"):
        schedule["next_start"] = now + 3600
        schedule["event_id"] = int(schedule["next_start"])
        schedule["announcement_sent_for"] = None
        _aura_save()
    app.job_queue.run_repeating(weekly_bomb_tick, interval=30, first=5,
                                job_kwargs={"misfire_grace_time": None})

async def aura_invite_reward(update:Update,context:ContextTypes.DEFAULT_TYPE):
    msg=update.effective_message; chat=update.effective_chat; inviter=update.effective_user
    if not msg or not msg.new_chat_members or not chat or chat.type not in ("group","supergroup"):
        return
    if not _ag(chat.id).get("enabled") or not inviter or inviter.is_bot:
        return
    inviter_player=_ap(chat.id,inviter.id)
    if not inviter_player.get("joined") or inviter_player.get("suspicious") or _aura_active(inviter_player):
        return
    awarded=0
    now=time.time()
    for added in msg.new_chat_members:
        if not added or added.is_bot or added.id==inviter.id:
            continue
        key=f"{chat.id}:{added.id}"
        if key in AURA["invites_awarded"]:
            continue
        # Award immediately; the 48-hour period is only a retention check.
        applied=await _aura_apply_score(context,chat.id,inviter.id,100,f"Invited real user {added.id}",None)
        if not applied:
            continue
        AURA["invites_awarded"].append(key)
        AURA["invite_watch"][key]={
            "chat_id":int(chat.id), "member_id":int(added.id),
            "inviter_id":int(inviter.id), "joined_at":now,
            "penalty_applied":False,
        }
        awarded+=1
    if awarded:
        _aura_save()
        await msg.reply_text(f"+{100 * awarded} AURA awarded immediately for inviting {awarded} real user(s). Stay for 48 hours to keep the reward.")


async def aura_invite_departure(update:Update,context:ContextTypes.DEFAULT_TYPE):
    """Apply -200 only when the invited member leaves themselves or is banned by their inviter within 48h."""
    event=update.chat_member
    if not event:
        return
    chat_id=event.chat.id
    old_status=event.old_chat_member.status
    new_status=event.new_chat_member.status
    if new_status not in ("left", "kicked") or old_status in ("left", "kicked"):
        return
    member_id=event.new_chat_member.user.id
    key=f"{chat_id}:{member_id}"
    watch=AURA.get("invite_watch",{}).get(key)
    if not watch or watch.get("penalty_applied"):
        return
    now=time.time()
    if now-float(watch.get("joined_at",0)) >= 48*60*60:
        AURA["invite_watch"].pop(key,None)
        _aura_save()
        return

    actor_id=event.from_user.id if event.from_user else None
    inviter_id=int(watch.get("inviter_id",0))
    # A voluntary leave is attributed to the member; a kick by the inviter
    # is attributed to the inviter. Any other admin/owner action is exempt.
    self_left=(actor_id == member_id and new_status == "left")
    inviter_banned=(actor_id == inviter_id and inviter_id != member_id and new_status == "kicked")
    AURA["invite_watch"].pop(key,None)
    if self_left or inviter_banned:
        inviter=_ap(chat_id,inviter_id)
        inviter["score"]=int(inviter.get("score",0))-200
        inviter.setdefault("history",[]).append({
            "time":now,"amount":-200,
            "reason":f"Invited user {member_id} left/was banned by inviter within 48 hours",
            "actor":actor_id,
        })
        _aura_save()
        try:
            await context.bot.send_message(
                chat_id,
                f"-200 AURA penalty: the invited member left or was banned by their inviter within 48 hours."
            )
        except Exception:
            pass
    else:
        # Removal by the group owner or another admin is not the inviter's fault.
        _aura_save()

async def aura_stop(update:Update,context:ContextTypes.DEFAULT_TYPE):
    if not update.effective_chat or update.effective_chat.type not in ("group", "supergroup"):
        return
    if not await _aura_group_owner(update,context): return await update.effective_message.reply_text("Only the group owner can stop AURA.")
    _ag(update.effective_chat.id)["enabled"]=False; _aura_save()
    await update.effective_message.reply_text("AURA has been paused in this group. All game activity is disabled; player data is preserved.")
async def aura_join(update:Update,context:ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    user = update.effective_user
    msg = update.effective_message
    if not chat or chat.type not in ("group", "supergroup"):
        return
    if not _ag(chat.id).get("enabled"):
        return await msg.reply_text("AURA is not active here.")
    p = _ap(chat.id, user.id)
    if p.get("joined"):
        return await msg.reply_text("You are already registered in AURA.")
    p["joined"] = True
    p["quiz_last"] = time.time()
    _aura_save()
    await msg.reply_text("You have joined AURA. Your initial question is below.")
    await _aura_send_question(context, user.id, chat.id, initial=True)

async def aura_score_cmd(update:Update,context:ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    user = update.effective_user
    if not chat or chat.type not in ("group", "supergroup"):
        return
    if not _ag(chat.id).get("enabled"):
        return await update.effective_message.reply_text("AURA is not active here.")
    p = _ap(chat.id, user.id)
    if not p.get("joined"):
        return await update.effective_message.reply_text("Join AURA first with /join.")
    await update.effective_message.reply_text(
        f"{user.first_name}\\nAURA: {p['score']}\\nRank: {_arank(p['score'])}"
    )
async def aura_profile(update:Update,context:ContextTypes.DEFAULT_TYPE):
    chat=update.effective_chat
    if not chat or chat.type not in ("group","supergroup"): return
    target=update.effective_message.reply_to_message.from_user if update.effective_message.reply_to_message else update.effective_user
    p=_ap(chat.id,target.id)
    if not p.get("joined"): return await update.effective_message.reply_text("This user has not joined AURA.")
    name=nicknames.get(str(target.id)) or target.full_name
    lines=[name,f"AURA: {p['score']}",f"Rank: {_arank(p['score'])}"]
    if int(p.get("penalty_wins", 0)) > 10: lines.append("Title: Striker")
    for q in AURA_QUESTIONS:
        ans=p.get("answers",{}).get(str(AURA_QUESTIONS.index(q)))
        if ans: lines.append(f"{q[5]}: {ans}")
    await update.effective_message.reply_text("\n".join(lines))
async def aura_top(update:Update,context:ContextTypes.DEFAULT_TYPE):
    chat=update.effective_chat
    if not chat or chat.type not in ("group","supergroup"): return
    g=_ag(chat.id); players=[(int(uid),p) for uid,p in g["players"].items() if p.get("joined")]
    players.sort(key=lambda x:x[1].get("score",0),reverse=True)
    if not players: return await update.effective_message.reply_text("No AURA players yet.")
    lines=["AURA LEADERBOARD"]
    for i,(uid,p) in enumerate(players,1):
        try: member=await context.bot.get_chat_member(chat.id,uid); name=member.user.full_name
        except Exception: name=f"Player {uid}"
        lines.append(f"{i}. {name} — {p['score']} ({_arank(p['score'])})")
    await update.effective_message.reply_text("\n".join(lines))
async def _aura_apply_score(context,chat_id,target_id,amount,reason,actor_id=None):
    p=_ap(chat_id,target_id)
    if _aura_active(p): return False
    p["score"]=int(p.get("score",0))+int(amount)
    p.setdefault("history",[]).append({"time":time.time(),"amount":amount,"reason":reason,"actor":actor_id})
    _aura_save()
    if p["score"]<=-100000:
        try:
            m=await context.bot.get_chat_member(chat_id,target_id)
            if m.status not in ("creator","administrator"):
                await context.bot.ban_chat_member(chat_id,target_id,until_date=int(time.time()+86400))
        except Exception as e: print(f"AURA auto-ban failed: {e}")
    return True
async def aura_score_phrase(update:Update,context:ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    chat = update.effective_chat
    actor = update.effective_user
    if not msg or not msg.text or not msg.reply_to_message or not chat or chat.type not in ("group", "supergroup") or not _ag(chat.id).get("enabled"):
        return
    phrase = _norm(msg.text)
    if phrase not in AURA_POSITIVE and phrase not in AURA_NEGATIVE:
        return
    scored_key = f"{chat.id}:{msg.reply_to_message.message_id}"
    if scored_key in AURA["scored_messages"]:
        return
    target = msg.reply_to_message.from_user
    if not target or target.is_bot or target.id == actor.id:
        return
    ap = _ap(chat.id, actor.id)
    tp = _ap(chat.id, target.id)
    if not ap.get("joined") or not tp.get("joined") or ap.get("suspicious") or _aura_active(ap) or _aura_cheat_suspended(tp):
        return
    positive = phrase in AURA_POSITIVE
    dynamic_reaction = phrase in AURA_PLUS_PHRASES or phrase in AURA_MINUS_PHRASES
    if dynamic_reaction:
        now = time.time()
        dynamic_uses = ap.setdefault("dynamic_aura_uses", [])
        # Keep only successful dynamic +Aura/-Aura uses from the last 24 hours.
        dynamic_uses[:] = [
            float(stamp) for stamp in dynamic_uses
            if now - float(stamp) < 86400
        ]
        if len(dynamic_uses) >= 3:
            remaining = max(0, int(86400 - (now - min(dynamic_uses))))
            hours, minutes = remaining // 3600, (remaining % 3600) // 60
            return await msg.reply_text(
                f"You have used all 3 +Aura/-Aura actions in the last 24 hours. "
                f"Try again in {hours}h {minutes}m."
            )
        actor_rank = _arank(int(ap.get("score", 0)))
        privileged = (
            actor_rank in ("HOMELANDER", "SOLDIER BOY")
            or await _aura_group_owner(update, context)
            or await _aura_owner(update)
        )
        if phrase in AURA_PLUS_PHRASES:
            amount = random.randint(20, 40) if privileged else random.randint(1, 19)
        else:
            amount = -random.randint(1, 19) if privileged else -random.randint(20, 40)
    else:
        amount = (AURA_POSITIVE if positive else AURA_NEGATIVE)[phrase]
    key = "positive" if positive else "negative"
    day = _aura_day()
    used = ap.setdefault(key, {})
    used[day] = int(used.get(day, 0))
    if used[day] >= 10:
        return await msg.reply_text("Daily scoring limit reached.")
    target_counter = None
    if not positive:
        target_counter = ap.setdefault("negative_targets", {})
        tkey = f"{day}:{target.id}"
        if target_counter.get(tkey, 0) >= 3:
            return await msg.reply_text("Daily negative-scoring limit for this player reached.")
    gif_unique = None
    if phrase in ("گیف شاهکار", "masterpiece gif", "گیف کصشر", "trash gif"):
        media = msg.reply_to_message.animation or msg.reply_to_message.document
        if not media:
            return
        gif_unique = media.file_unique_id
        if gif_unique in AURA["gif_scored"]:
            return
    applied = await _aura_apply_score(context, chat.id, target.id, amount, phrase, actor.id)
    if not applied:
        return
    used[day] += 1
    if target_counter is not None:
        target_counter[tkey] = target_counter.get(tkey, 0) + 1
    if gif_unique:
        AURA["gif_scored"][gif_unique] = target.id
    if dynamic_reaction:
        ap.setdefault("dynamic_aura_uses", []).append(time.time())
    AURA["scored_messages"].append(scored_key)
    AURA["scoring_actions"].append(f"{chat.id}:{msg.message_id}")
    _aura_save()
    # The score announcement belongs under the original message being scored,
    # not under the scorer's command/reaction message.
    await context.bot.send_message(
        chat_id=chat.id,
        text=f"{amount:+} AURA",
        reply_to_message_id=msg.reply_to_message.message_id,
        allow_sending_without_reply=True,
    )

async def _aura_send_question(context,user_id,chat_id,initial=False):
    p = _ap(chat_id, user_id)
    if p.get("pending_question"):
        return None
    remaining = [i for i in range(len(AURA_QUESTIONS)) if str(i) not in p.get("asked", [])]
    if not remaining:
        return None
    idx = random.choice(remaining)
    p.setdefault("asked", []).append(str(idx))
    if not initial:
        p["quiz_last"] = time.time()
    keyboard = InlineKeyboardMarkup([[
        InlineKeyboardButton("1 - 👍🏼 YES", callback_data=f"aquiz:{chat_id}:{user_id}:{idx}:1"),
        InlineKeyboardButton("2 - 👎🏼 NO", callback_data=f"aquiz:{chat_id}:{user_id}:{idx}:0")
    ]])
    sent = await context.bot.send_message(
        chat_id=chat_id,
        text=AURA_QUESTIONS[idx][0] + "\\n\\nYou have 2 minutes to answer.",
        reply_markup=keyboard
    )
    p["pending_question"] = {
        "idx": idx, "message_id": sent.message_id,
        "expires_at": time.time() + 120
    }
    _aura_save()
    context.job_queue.run_once(
        aura_quiz_expire, 120,
        data={"chat": chat_id, "user": user_id, "idx": idx, "message": sent.message_id},
        name=f"auraquiz:{chat_id}:{user_id}:{idx}"
    )
    return sent

async def aura_quiz(update:Update,context:ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    user = update.effective_user
    msg = update.effective_message
    if not chat or chat.type not in ("group", "supergroup"):
        return
    if not _ag(chat.id).get("enabled"):
        return await msg.reply_text("AURA is not active here.")
    p = _ap(chat.id, user.id)
    if not p.get("joined"):
        return await msg.reply_text("Join AURA first with /join.")
    if p.get("suspicious") or _aura_active(p):
        return await msg.reply_text("Quiz access is temporarily restricted.")
    if p.get("pending_question"):
        return await msg.reply_text("You already have an unanswered question.")
    now = time.time()
    if now - float(p.get("quiz_last", 0)) < 86400:
        return await msg.reply_text("You can request another quiz once every 24 hours.")
    remaining = [i for i in range(len(AURA_QUESTIONS)) if str(i) not in p.get("asked", [])]
    if not remaining:
        return await msg.reply_text("You have completed all available questions.")
    sent = await _aura_send_question(context, user.id, chat.id)
    if not sent:
        return await msg.reply_text("No quiz question is available.")
    await msg.reply_text("Your quiz question is posted in this group.")

async def aura_quiz_expire(context:ContextTypes.DEFAULT_TYPE):
    d = context.job.data
    p = _ap(d["chat"], d["user"])
    pending = p.get("pending_question")
    if not pending or int(pending.get("idx", -1)) != int(d["idx"]):
        return
    if str(d["idx"]) in p.get("answers", {}) or str(d["idx"]) in p.get("expired", []):
        return
    if time.time() < float(pending.get("expires_at", 0)):
        return
    p.setdefault("expired", []).append(str(d["idx"]))
    p["pending_question"] = None
    p["score"] = int(p.get("score", 0)) - 100
    p.setdefault("history", []).append({"time": time.time(), "amount": -100, "reason": "quiz timeout"})
    _aura_save()
    try:
        await context.bot.edit_message_text(
            chat_id=d["chat"], message_id=d["message"], text="Time is up. -100 AURA."
        )
    except Exception:
        pass

async def aura_quiz_callback(update:Update,context:ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    try:
        _, chat_id, user_id, idx, answer = q.data.split(":")
        chat_id, user_id, idx, answer = int(chat_id), int(user_id), int(idx), int(answer)
    except Exception:
        await q.answer()
        return
    if q.from_user.id != user_id:
        return await q.answer("This quiz belongs to another player.", show_alert=True)
    if not q.message or q.message.chat.id != chat_id:
        return await q.answer("This quiz belongs to another group.", show_alert=True)
    p = _ap(chat_id, user_id)
    key = str(idx)
    pending = p.get("pending_question")
    if key in p.get("answers", {}):
        return await q.answer("This question has already been answered.", show_alert=True)
    if key in p.get("expired", []) or not pending or int(pending.get("idx", -1)) != idx:
        return await q.answer("This question has expired.", show_alert=True)
    if time.time() >= float(pending.get("expires_at", 0)):
        p.setdefault("expired", []).append(key)
        p["pending_question"] = None
        p["score"] = int(p.get("score", 0)) - 100
        p.setdefault("history", []).append({"time": time.time(), "amount": -100, "reason": "quiz timeout"})
        _aura_save()
        try:
            await q.edit_message_text("Time is up. -100 AURA.")
        except Exception:
            pass
        return await q.answer("This question has expired.", show_alert=True)
    item = AURA_QUESTIONS[idx]
    yes = answer == 1
    lo, hi = (item[1], item[2]) if yes else (item[3], item[4])
    points = random.randint(min(lo, hi), max(lo, hi))
    p.setdefault("answers", {})[key] = "YES" if yes else "NO"
    p["pending_question"] = None
    p["score"] = int(p.get("score", 0)) + points
    p.setdefault("history", []).append({"time": time.time(), "amount": points, "reason": "quiz"})
    _aura_save()
    await q.answer()
    await q.edit_message_text(f"Answer recorded: {'YES' if yes else 'NO'}\\n{points:+} AURA")

AURA_BET_RULES = {
    3: {"reward": 400, "penalty": 600},
    5: {"reward": 500, "penalty": 500},
    7: {"reward": 1000, "penalty": 300},
}

async def aura_bet(update:Update, context:ContextTypes.DEFAULT_TYPE):
    """Register or inspect a consecutive-win bet in the current group."""
    chat = update.effective_chat
    user = update.effective_user
    msg = update.effective_message
    if not chat or chat.type not in ("group", "supergroup") or not user or not msg:
        return
    if not _ag(chat.id).get("enabled"):
        return await msg.reply_text("AURA is not active here.")
    profile = _ap(chat.id, user.id)
    if not profile.get("joined"):
        return await msg.reply_text("Join AURA first with /join.")

    bets = _ag(chat.id)["bets"]
    user_key = str(user.id)
    active = bets.get(user_key)

    if not context.args:
        if active:
            return await msg.reply_text(
                f"Your active bet: {active['target']} consecutive wins. "
                f"Progress: {active.get('wins', 0)}/{active['target']}."
            )
        return await msg.reply_text(
            "BET WITH VOUGHTBOT\\n"
            "Choose your consecutive-win target:\\n"
            "/bet 3 — win 3 in a row: +400 AURA; any loss: -600 AURA\\n"
            "/bet 5 — win 5 in a row: +500 AURA; any loss: -500 AURA\\n"
            "/bet 7 — win 7 in a row: +1000 AURA; any loss: -300 AURA\\n"
            "The bet starts with your next completed fight. Any loss ends the bet and applies its penalty."
        )

    try:
        target = int(context.args[0])
    except (ValueError, TypeError):
        target = 0
    if target not in AURA_BET_RULES or len(context.args) != 1:
        return await msg.reply_text("Choose one target: /bet 3, /bet 5, or /bet 7.")
    if active:
        return await msg.reply_text(
            f"You already have an active bet ({active['target']} wins, "
            f"progress {active.get('wins', 0)}/{active['target']}). "
            "It must finish before you can register another bet."
        )

    bets[user_key] = {"target": target, "wins": 0, "created": time.time()}
    _aura_save()
    reward = AURA_BET_RULES[target]["reward"]
    penalty = AURA_BET_RULES[target]["penalty"]
    await msg.reply_text(
        f"BET REGISTERED: {target} consecutive wins.\\n"
        f"Reward: +{reward} AURA | If you lose any fight: -{penalty} AURA.\\n"
        "Your next completed fight starts the bet."
    )


def _aura_settle_bet(chat_id, user_id, won):
    """Count one completed fight for a player's active bet; return a result line."""
    bets = _ag(chat_id)["bets"]
    key = str(user_id)
    bet = bets.get(key)
    if not bet:
        return None

    target = int(bet.get("target", 0))
    rules = AURA_BET_RULES.get(target)
    if not rules:
        bets.pop(key, None)
        return None

    profile = _ap(chat_id, user_id)
    now = time.time()
    if won:
        bet["wins"] = int(bet.get("wins", 0)) + 1
        if bet["wins"] < target:
            return f"Bet progress: {bet['wins']}/{target} consecutive wins."
        amount = rules["reward"]
        profile["score"] = int(profile.get("score", 0)) + amount
        profile.setdefault("history", []).append({
            "time": now, "amount": amount, "reason": f"AURA bet: {target} consecutive wins"
        })
        bets.pop(key, None)
        return f"BET WON: {target} consecutive wins! +{amount} AURA."
    else:
        amount = -rules["penalty"]
        profile["score"] = int(profile.get("score", 0)) + amount
        profile.setdefault("history", []).append({
            "time": now, "amount": amount, "reason": f"AURA bet failed ({bet.get('wins', 0)}/{target} wins)"
        })
        bets.pop(key, None)
        return f"BET FAILED: streak ended. {amount} AURA."


async def aura_fight(update:Update,context:ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    user = update.effective_user
    msg = update.effective_message
    if not chat or chat.type not in ("group", "supergroup"):
        return
    if not _ag(chat.id).get("enabled"):
        return await msg.reply_text("AURA is not active here.")
    p = _ap(chat.id, user.id)
    if not p.get("joined") or p.get("suspicious") or _aura_active(p):
        return await msg.reply_text("You cannot start a battle right now.")
    if not context.args or not context.args[0].isdigit():
        return await msg.reply_text("Usage: /fight <stake>")
    stake = int(context.args[0])
    rank = _arank(p["score"])
    if stake < 1 or (rank not in ("HOMELANDER", "SOLDIER BOY") and stake > 300):
        return await msg.reply_text("Invalid stake for your rank.")
    if int(p.get("score", 0)) < stake:
        return await msg.reply_text("You must have at least the stake amount in AURA.")
    cid = str(int(time.time() * 1000)) + str(user.id)
    AURA["challenges"][cid] = {
        "chat": chat.id, "challenger": user.id, "stake": stake,
        "created": time.time(), "status": "open"
    }
    _aura_save()
    kb = InlineKeyboardMarkup([[InlineKeyboardButton("⚔️ ACCEPT CHALLENGE", callback_data=f"afight:{cid}")]])
    sent = await msg.reply_text(
        f"Is anyone willing to fight {user.full_name} for {stake} AURA?",
        reply_markup=kb
    )
    context.job_queue.run_once(
        aura_expire_challenge, 1800,
        data={"id": cid, "chat": chat.id, "message": sent.message_id},
        name=f"aura-fight:{cid}"
    )

async def aura_expire_challenge(context:ContextTypes.DEFAULT_TYPE):
    d = context.job.data
    challenge = AURA["challenges"].get(d["id"])
    if challenge and challenge.get("status") == "open":
        challenge["status"] = "expired"
        _aura_save()
        try:
            await context.bot.edit_message_text(
                chat_id=d["chat"], message_id=d["message"], text="This AURA challenge has expired."
            )
        except Exception:
            pass

async def aura_fight_callback(update:Update,context:ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    cid = q.data.split(":", 1)[1]
    challenge = AURA["challenges"].get(cid)
    if not challenge or challenge.get("status") != "open" or time.time() - challenge["created"] > 1800:
        await q.answer("This challenge has expired.", show_alert=True)
        return
    chat_id = int(challenge["chat"])
    if not q.message or q.message.chat.id != chat_id:
        return await q.answer("This challenge belongs to another group.", show_alert=True)
    uid = q.from_user.id
    challenger_id = int(challenge["challenger"])
    stake = int(challenge["stake"])
    if uid == challenger_id:
        return await q.answer("You cannot accept your own challenge.", show_alert=True)
    challenger = _ap(chat_id, challenger_id)
    accepter = _ap(chat_id, uid)
    if (not accepter.get("joined") or accepter.get("suspicious") or _aura_active(accepter)
            or challenger.get("suspicious") or _aura_active(challenger)):
        return await q.answer("You are not eligible for this battle.", show_alert=True)
    if int(challenger.get("score", 0)) < stake or int(accepter.get("score", 0)) < stake:
        return await q.answer("Both players must still have at least the stake amount.", show_alert=True)
    challenge["status"] = "done"
    ra, rb = _arank(challenger["score"]), _arank(accepter["score"])
    odds = {"HOMELANDER": 80, "SOLDIER BOY": 65, "BUTCHER": 55}
    if ra == rb:
        chance = 50
    else:
        a_is_higher = next(i for i, x in enumerate(AURA_RANKS) if x[0] == ra) < next(i for i, x in enumerate(AURA_RANKS) if x[0] == rb)
        higher = ra if a_is_higher else rb
        higher_chance = odds.get(higher, 50)
        chance = higher_chance if a_is_higher else 100 - higher_chance
    challenger_wins = random.randrange(100) < chance
    winner, loser = (challenger_id, uid) if challenger_wins else (uid, challenger_id)
    winner_profile = _ap(chat_id, winner)
    loser_profile = _ap(chat_id, loser)
    winner_profile["score"] = int(winner_profile.get("score", 0)) + stake
    winner_profile.setdefault("history", []).append({"time": time.time(), "amount": stake, "reason": "battle win", "actor": loser})
    loser_profile["score"] = int(loser_profile.get("score", 0)) - stake
    loser_profile.setdefault("history", []).append({"time": time.time(), "amount": -stake, "reason": "battle loss", "actor": winner})

    # Every completed fight counts for both participants, whether they created
    # or accepted the challenge. Expired/unaccepted challenges never count.
    winner_bet_result = _aura_settle_bet(chat_id, winner, True)
    loser_bet_result = _aura_settle_bet(chat_id, loser, False)

    _aura_save()
    winner_name = q.from_user.first_name if winner == uid else "Challenger"
    result_text = f"🏆 {winner_name} wins!\\n+{stake} AURA"
    if winner_bet_result:
        result_text += f"\\n\\n{winner_bet_result}"
    if loser_bet_result:
        result_text += f"\\n{loser_bet_result}"
    await q.answer()
    await q.edit_message_text(result_text)

async def aura_owner_score(update:Update,context:ContextTypes.DEFAULT_TYPE):
    msg=update.effective_message; chat=update.effective_chat
    if not msg or not msg.reply_to_message or not chat or chat.type not in ("group","supergroup"): return
    m=re.fullmatch(r"([+-])Aura(\d+)",msg.text or "",re.I)
    if not m: return
    if not await _aura_group_owner(update,context) and not await _aura_owner(update): return
    if not AURA.get("manual_adjustment_enabled", True):
        return await msg.reply_text("This feature is currently unavailable.")
    target=msg.reply_to_message.from_user
    if not target: return
    amount=int(m.group(2))*(1 if m.group(1)=="+" else -1); p=_ap(chat.id,update.effective_user.id); key="owner_add" if amount>0 else "owner_sub"; day=_aura_day(); used=p.setdefault(key,{})
    if not await _aura_owner(update):
        used[day]=int(used.get(day,0))
        if used[day]+abs(amount)>10000: return await msg.reply_text("Daily owner adjustment limit reached.")
        used[day]+=abs(amount)
    target_profile=_ap(chat.id,target.id)
    if not target_profile.get("joined"):
        return await msg.reply_text("That user has not joined AURA in this group.")
    await _aura_apply_score(context,chat.id,target.id,amount,"group owner adjustment",update.effective_user.id); _aura_save()
    await msg.reply_text(f"AURA updated: {amount:+}")
async def aura_cheat_report(update:Update,context:ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    chat = update.effective_chat
    reporter = update.effective_user
    if not msg or msg.text != "ثبت خایمالی" or not msg.reply_to_message:
        return
    if not chat or chat.type not in ("group", "supergroup") or not _ag(chat.id).get("enabled"):
        return
    scoring_message = msg.reply_to_message
    if not scoring_message.from_user or scoring_message.from_user.is_bot or not scoring_message.reply_to_message:
        return await msg.reply_text("Reply directly to a valid AURA scoring message.")
    scoring_phrase = _norm(scoring_message.text or "")
    if scoring_phrase not in AURA_POSITIVE and scoring_phrase not in AURA_NEGATIVE:
        return await msg.reply_text("The replied-to message is not an AURA scoring phrase.")
    if f"{chat.id}:{scoring_message.message_id}" not in AURA.get("scoring_actions", []):
        return await msg.reply_text("That message was not processed as a valid AURA scoring action.")
    target = scoring_message.from_user
    if target.id == reporter.id:
        return await msg.reply_text("You cannot report your own scoring message.")
    target_profile = _ap(chat.id, target.id)
    if not target_profile.get("joined"):
        return await msg.reply_text("The author of that scoring message is not an AURA player.")
    reporter_is_exempt = await _aura_owner(update) or await _aura_group_owner(update, context)
    if not reporter_is_exempt and reporter.id in AURA["snitch_used"]:
        return await msg.reply_text("You have already used your one-time report.")
    if not reporter_is_exempt:
        AURA["snitch_used"].append(reporter.id)
    target_profile["cheat_until"] = time.time() + 86400
    _aura_save()
    await msg.reply_text("24-hour message-scoring restriction applied to the author of that scoring message.")

async def aura_farm(update:Update,context:ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    user = update.effective_user
    msg = update.effective_message
    if not chat or chat.type not in ("group", "supergroup") or not user or not msg:
        return
    if not _ag(chat.id).get("enabled"):
        return await msg.reply_text("AURA is not active here.")
    p = _ap(chat.id, user.id)
    if not p.get("joined"):
        return await msg.reply_text("Join AURA first with /join.")
    now = time.time()
    last_farm = float(p.get("farm_last", 0) or 0)
    remaining = 86400 - (now - last_farm)
    if remaining > 0:
        hours = int(remaining // 3600)
        minutes = int((remaining % 3600) // 60)
        return await msg.reply_text(
            f"You have already farmed today. Try again in {hours}h {minutes}m."
        )
    amount = random.randint(-10, 60)
    p["farm_last"] = now
    p["score"] = int(p.get("score", 0)) + amount
    p.setdefault("history", []).append({
        "time": now, "amount": amount, "reason": "daily AURA farming"
    })
    _aura_save()
    await msg.reply_text(
        f"DAILY AURA FARMING\\nToday's AURA: {amount:+}\\n"
        f"Your current score: {p['score']} AURA"
    )


async def aura_bomb(update:Update,context:ContextTypes.DEFAULT_TYPE):
    """One group-wide bomb every 24 hours; the caller cannot be selected."""
    chat = update.effective_chat
    actor = update.effective_user
    msg = update.effective_message
    if not chat or chat.type not in ("group", "supergroup") or not actor or not msg:
        return
    group = _ag(chat.id)
    if not group.get("enabled"):
        return await msg.reply_text("AURA is not active here.")
    actor_profile = _ap(chat.id, actor.id)
    if not actor_profile.get("joined"):
        return await msg.reply_text("Join AURA first with /join.")

    now = time.time()
    last_bomb = float(group.get("bomb_last", 0) or 0)
    remaining = 86400 - (now - last_bomb)
    if remaining > 0:
        hours = int(remaining // 3600)
        minutes = int((remaining % 3600) // 60)
        return await msg.reply_text(
            f"The daily bomb has already been used. Try again in {hours}h {minutes}m."
        )

    eligible = []
    for uid, profile in group.get("players", {}).items():
        try:
            candidate_id = int(uid)
        except (TypeError, ValueError):
            continue
        if candidate_id == actor.id or not profile.get("joined") or _aura_active(profile):
            continue
        # Leaving the Telegram group does not remove the AURA profile or score,
        # but an absent member must never be selected for the daily bomb.
        if await _is_current_group_member(context, chat.id, candidate_id):
            eligible.append(candidate_id)
    if not eligible:
        return await msg.reply_text("There is no other eligible AURA player to receive the bomb.")

    target_id = random.choice(eligible)
    amount = -random.randint(20, 120)
    applied = await _aura_apply_score(
        context, chat.id, target_id, amount, "daily AURA bomb", actor.id
    )
    if not applied:
        return await msg.reply_text("The bomb could not be applied. No cooldown was used.")

    group["bomb_last"] = now
    group["bomb_actor"] = actor.id
    group["bomb_target"] = target_id
    group["bomb_amount"] = amount
    _aura_save()

    try:
        target_member = await context.bot.get_chat_member(chat.id, target_id)
        target_name = target_member.user.full_name
    except Exception:
        target_name = "Player"
    target_mention = f'<a href="tg://user?id={target_id}">{html_escape(target_name)}</a>'
    actor_mention = f'<a href="tg://user?id={actor.id}">{html_escape(actor.full_name)}</a>'
    await msg.reply_text(
        f"💣 {target_mention}, you were hit by the daily AURA bomb!\n"
        f"At the command of {actor_mention}, {abs(amount)} AURA was deducted from your score.",
        parse_mode="HTML"
    )


async def aura_history(update:Update,context:ContextTypes.DEFAULT_TYPE):
    chat=update.effective_chat; user=update.effective_user
    if not chat or chat.type not in ("group","supergroup"): return
    p=_ap(chat.id,user.id); entries=p.get("history",[])[-10:]
    lines=["YOUR AURA HISTORY"]+[f"{x['amount']:+} — {x['reason']}" for x in reversed(entries)]
    await update.effective_message.reply_text("\n".join(lines))

# ===================== AURA ROULETTE =====================
ROULETTE_FILE = persistent_file("aura_roulette_config.json")
ROULETTE_RESULTS = ["x8", "x2", "x0", "minus1", "plus50", "plus100", "plus150", "pooch"]
ROULETTE_LABELS = {
    "x8": "×8", "x2": "×2", "x0": "×0", "minus1": "×−1",
    "plus50": "+50", "plus100": "+100", "plus150": "+150", "pooch": "POOCH"
}

def _roulette_load():
    data = _load_json_dict(ROULETTE_FILE, {})
    data.setdefault("ready", False)
    data.setdefault("animations", {})
    data.setdefault("draft", None)
    data.setdefault("edit_pending", None)
    return data

ROULETTE_CONFIG = _roulette_load()

def _roulette_save():
    _save_json(ROULETTE_FILE, ROULETTE_CONFIG)

async def _roulette_is_owner(update):
    return await _aura_owner(update)

async def roulette_setup(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    if not chat or chat.type != "private" or not await _roulette_is_owner(update):
        return
    ROULETTE_CONFIG["draft"] = {"owner_id": update.effective_user.id, "step": 0, "animations": {}}
    _roulette_save()
    await update.effective_message.reply_text(
        "🎰 Roulette setup started.\n"
        "Please send the ×8 animation as a Telegram GIF/Animation.\n"
        "Your currently active roulette will remain unchanged until final confirmation."
    )

async def roulette_edit(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    if not chat or chat.type != "private" or not await _roulette_is_owner(update):
        return
    if not ROULETTE_CONFIG.get("ready"):
        return await update.effective_message.reply_text("Please complete and confirm all 8 GIFs first using /roulette_setup.")
    rows = [[InlineKeyboardButton(ROULETTE_LABELS[k], callback_data=f"roulette_edit:{k}")] for k in ROULETTE_RESULTS]
    await update.effective_message.reply_text(
        "Which roulette animation would you like to replace? Only the selected result's GIF will be changed.",
        reply_markup=InlineKeyboardMarkup(rows)
    )

async def roulette_setup_animation(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if "teamfight_setup_animation" in globals() and await teamfight_setup_animation(update, context):
        return
    msg = update.effective_message
    user = update.effective_user
    chat = update.effective_chat
    if not msg or not user or not chat or chat.type != "private" or not await _roulette_is_owner(update):
        return
    animation = msg.animation
    if not animation:
        return
    edit_pending = ROULETTE_CONFIG.get("edit_pending") or {}
    edit_key = edit_pending.get("key") if int(edit_pending.get("owner_id", 0)) == user.id else None
    if edit_key in ROULETTE_RESULTS:
        ROULETTE_CONFIG.setdefault("animations", {})[edit_key] = animation.file_id
        ROULETTE_CONFIG["edit_pending"] = None
        _roulette_save()
        return await msg.reply_text(f"✅ The {ROULETTE_LABELS[edit_key]} animation has been replaced and saved. The roulette remains active.")

    draft = ROULETTE_CONFIG.get("draft")
    if not draft or int(draft.get("owner_id", 0)) != user.id:
        return
    step = int(draft.get("step", 0))
    if step < 0 or step >= len(ROULETTE_RESULTS):
        return
    key = ROULETTE_RESULTS[step]
    draft.setdefault("animations", {})[key] = animation.file_id
    draft["step"] = step + 1
    _roulette_save()
    if draft["step"] < len(ROULETTE_RESULTS):
        next_key = ROULETTE_RESULTS[draft["step"]]
        return await msg.reply_text(
            f"✅ Saved the {ROULETTE_LABELS[key]} animation.\n"
            f"Step {draft['step'] + 1} of 8: Please send the {ROULETTE_LABELS[next_key]} animation."
        )

    for result_key in ROULETTE_RESULTS:
        try:
            await context.bot.send_animation(
                chat_id=chat.id, animation=draft["animations"][result_key],
                caption=f"Preview: {ROULETTE_LABELS[result_key]}"
            )
        except Exception as exc:
            return await msg.reply_text(f"❌ Could not send the {ROULETTE_LABELS[result_key]} preview: {exc}\nThe previous active setup is unchanged.")
    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("✅ Confirm and activate", callback_data="roulette_setup:confirm")],
        [InlineKeyboardButton("❌ Cancel", callback_data="roulette_setup:cancel")]
    ])
    await msg.reply_text("All 8 animations have been received. Review the previews, then confirm to activate the roulette.", reply_markup=keyboard)

async def roulette_setup_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    if not await _roulette_is_owner(update) or not update.effective_chat or update.effective_chat.type != "private":
        return await query.edit_message_text("Only the bot owner can confirm roulette settings.")
    draft = ROULETTE_CONFIG.get("draft")
    if not draft or int(draft.get("owner_id", 0)) != update.effective_user.id:
        return await query.edit_message_text("No pending roulette setup was found.")
    if query.data.endswith(":cancel"):
        ROULETTE_CONFIG["draft"] = None
        _roulette_save()
        return await query.edit_message_text("The new setup was cancelled. The previous active setup remains unchanged.")
    animations = draft.get("animations", {})
    if any(k not in animations for k in ROULETTE_RESULTS):
        return await query.edit_message_text("The setup is incomplete. Please run /roulette_setup again.")
    ROULETTE_CONFIG["animations"] = animations
    ROULETTE_CONFIG["ready"] = True
    ROULETTE_CONFIG["draft"] = None
    _roulette_save()
    await query.edit_message_text("✅ AURA Roulette is now active! All 8 outcomes have an equal 12.5% chance.")

async def roulette_reveal(context: ContextTypes.DEFAULT_TYPE):
    data = context.job.data
    chat_id = int(data["chat_id"])
    spin_id = str(data["spin_id"])
    group = _ag(chat_id)
    pending = group.setdefault("roulette_pending", [])
    record = next((x for x in pending if str(x.get("spin_id")) == spin_id), None)
    if not record:
        return
    pending.remove(record)
    _aura_save()
    text = (
        f"🎰 ROULETTE RESULT for {html_escape(record['name'])}: <b>{ROULETTE_LABELS[record['result']]}</b>\n"
        f"AURA change: <b>{int(record['delta']):+,} AURA</b>\n"
        f"New balance: <b>{int(record['score']):,} AURA</b>\n"
        + ("Free first spin" if record.get("free") else f"Spin fee: {int(record.get('fee', 0))} AURA")
    )
    try:
        await context.bot.send_message(chat_id=chat_id, text=text, parse_mode="HTML", reply_to_message_id=int(record["animation_message_id"]))
    except Exception as exc:
        print(f"AURA roulette reveal failed for {chat_id}: {exc}")

async def roulette_edit_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    if not await _roulette_is_owner(update) or not update.effective_chat or update.effective_chat.type != "private":
        return await query.edit_message_text("Only the bot owner can edit roulette animations.")
    key = query.data.split(":", 1)[1]
    if key not in ROULETTE_RESULTS:
        return await query.edit_message_text("Invalid roulette result.")
    ROULETTE_CONFIG["edit_pending"] = {"owner_id": update.effective_user.id, "key": key}
    _roulette_save()
    await query.edit_message_text(f"Please send the new animation for {ROULETTE_LABELS[key]}. Only this GIF will be replaced.")

async def aura_roulette(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat = update.effective_chat
    user = update.effective_user
    msg = update.effective_message
    if not chat or chat.type not in ("group", "supergroup") or not user or not msg:
        return
    group = _ag(chat.id)
    if not group.get("enabled"):
        return await msg.reply_text("Roulette is available only in groups where the AURA game is enabled.")
    profile = group.get("players", {}).get(str(user.id))
    if not profile or not profile.get("joined"):
        return await msg.reply_text("Join the AURA game in this group with /join before using the roulette.")
    if not ROULETTE_CONFIG.get("ready") or any(k not in ROULETTE_CONFIG.get("animations", {}) for k in ROULETTE_RESULTS):
        return await msg.reply_text("The roulette has not been configured and confirmed by the bot owner yet.")

    now = time.time()
    cycles = group.setdefault("roulette_cycle", {})
    cycle = cycles.setdefault(str(user.id), {"started_at": 0, "spins": 0})
    started_at = float(cycle.get("started_at", 0) or 0)
    if not started_at or now - started_at >= 86400:
        cycle = {"started_at": now, "spins": 0}
        cycles[str(user.id)] = cycle
    spin_number = int(cycle.get("spins", 0) or 0)
    profile.setdefault("gift_inventory", {"bomb": 0, "superbomb": 0, "theft": {}, "roulette": 0})
    gift_credits = int(profile["gift_inventory"].get("roulette", 0))
    use_gift_credit = spin_number > 0 and gift_credits > 0
    fees = [0, 50, 150, 300, 1000]
    if spin_number >= len(fees) and not use_gift_credit:
        remaining = max(0, int(86400 - (now - float(cycle["started_at"]))))
        hours, minutes = divmod(remaining // 60, 60)
        return await msg.reply_text(f"Daily roulette limit reached. Try again in {hours}h {minutes}m.")
    fee = 0 if use_gift_credit else fees[spin_number]
    old_score = int(profile.get("score", 0))
    if use_gift_credit:
        profile["gift_inventory"]["roulette"] = gift_credits - 1
    if fee and old_score < fee:
        return await msg.reply_text(f"Not enough AURA. This spin costs {fee} AURA. Your balance has not changed.")
    free = (spin_number == 0)
    base_score = old_score - fee
    result = random.choice(ROULETTE_RESULTS)  # uniform: exactly 1/8 per result
    if result == "x8": new_score = base_score * 8
    elif result == "x2": new_score = base_score * 2
    elif result == "x0": new_score = 0
    elif result == "minus1": new_score = base_score if base_score < 0 else -base_score
    elif result == "plus50": new_score = base_score + 50
    elif result == "plus100": new_score = base_score + 100
    elif result == "plus150": new_score = base_score + 150
    else: new_score = base_score

    profile["score"] = int(new_score)
    delta = int(new_score - old_score)
    profile.setdefault("history", []).append({
        "time": now, "amount": delta,
        "reason": f"AURA roulette {ROULETTE_LABELS[result]}" + (" (paid spin: 50 AURA fee)" if fee else " (free spin)"),
        "actor": user.id
    })
    if not use_gift_credit:
        cycle["spins"] = spin_number + 1
    _aura_save()
    if profile["score"] <= -100000:
        try:
            member = await context.bot.get_chat_member(chat.id, user.id)
            if member.status not in ("creator", "administrator"):
                await context.bot.ban_chat_member(chat.id, user.id, until_date=int(now + 86400))
        except Exception as exc:
            print(f"AURA roulette auto-ban failed: {exc}")

    try:
        animation_message = await context.bot.send_animation(
            chat_id=chat.id, animation=ROULETTE_CONFIG["animations"][result],
            reply_to_message_id=msg.message_id
        )
        spin_id = f"{user.id}:{int(now * 1000)}"
        pending = group.setdefault("roulette_pending", [])
        pending.append({
            "spin_id": spin_id, "user_id": user.id, "name": user.full_name,
            "result": result, "delta": delta, "score": new_score, "free": free, "fee": fee,
            "animation_message_id": animation_message.message_id,
        })
        _aura_save()
        context.job_queue.run_once(
            roulette_reveal, 5,
            data={"chat_id": chat.id, "spin_id": spin_id},
            name=f"roulette_reveal_{chat.id}_{spin_id}"
        )
    except Exception as exc:
        # Score is persisted even if Telegram rejects the animation; reveal the result immediately.
        await msg.reply_text(f"Roulette result: {ROULETTE_LABELS[result]}. The animation could not be sent: {exc}")

# ===================== WEEKLY BOMBING DAY =====================
WEEKLY_BOMB_SECONDS = 7 * 86400
WEEKLY_BOMB_WINDOW = 24 * 3600

async def _weekly_bomb_announce(context, chat_id, text, keyboard=None):
    try:
        await context.bot.send_message(chat_id=chat_id, text=text, reply_markup=keyboard)
    except Exception as exc:
        print(f"Weekly bombing announcement failed for {chat_id}: {exc}")

async def weekly_bomb_tick(context: ContextTypes.DEFAULT_TYPE):
    now = time.time()
    schedule = AURA.setdefault("weekly_bomb_schedule", {})
    next_start = float(schedule.get("next_start", 0) or 0)
    if not next_start:
        schedule["next_start"] = now + 3600
        schedule["event_id"] = int(schedule["next_start"])
        schedule["announcement_sent_for"] = None
        _aura_save()
        return

    # Send the next week's notice exactly 24 hours before the event.
    event_id = int(schedule.get("event_id", next_start))
    announced = schedule.get("announcement_sent_for")
    if schedule.get("last_started_event") is not None and next_start - 86400 <= now < next_start and announced != event_id:
        for gid, group in list(AURA.get("groups", {}).items()):
            if group.get("enabled"):
                await _weekly_bomb_announce(context, int(gid),
                    "💣 WEEKLY BOMBING DAY\nTomorrow the bombing event begins. Every registered AURA player will receive one bomb.")
        schedule["announcement_sent_for"] = event_id
        _aura_save()

    # First deployment notice: one hour after installation, not one day before.
    if next_start - now <= 3600 and announced != event_id and event_id == int(next_start):
        # This branch also handles the first hour notice. Later weeks use the 24h notice above.
        if not schedule.get("first_release_notice_sent"):
            for gid, group in list(AURA.get("groups", {}).items()):
                if group.get("enabled"):
                    await _weekly_bomb_announce(context, int(gid),
                        "💣 WEEKLY BOMBING DAY\nThe first event starts in one hour! Every registered AURA player will receive one bomb.")
            schedule["first_release_notice_sent"] = True
            _aura_save()

    if now >= next_start:
        for gid, group in list(AURA.get("groups", {}).items()):
            if not group.get("enabled"):
                continue
            players = group.get("players", {})
            participants = {uid: {"used": False} for uid, player in players.items() if player.get("joined")}
            event = {"event_id": event_id, "started_at": next_start,
                     "ends_at": next_start + WEEKLY_BOMB_WINDOW,
                     "participants": participants, "closed": False}
            group["weekly_bomb_event"] = event
            if participants:
                rows = []
                for uid, player in players.items():
                    if player.get("joined"):
                        try:
                            member = await context.bot.get_chat_member(int(gid), int(uid))
                            name = member.user.full_name
                        except Exception:
                            name = f"Player {uid}"
                        rows.append(InlineKeyboardButton(name[:60], callback_data=f"wbomb:{event_id}:{uid}"))
                keyboard_rows = [rows[i:i+2] for i in range(0, len(rows), 2)]
                keyboard_rows.append([InlineKeyboardButton("🎲 Random Target", callback_data=f"wbomb:{event_id}:random")])
                keyboard = InlineKeyboardMarkup(keyboard_rows)
                await _weekly_bomb_announce(context, int(gid),
                    "💣 BOMBING DAY IS LIVE!\nYou have 24 hours to use your bomb. Tap a player's name, or choose Random Target. Each player can use one bomb; players can be targeted multiple times.", keyboard)
            else:
                await _weekly_bomb_announce(context, int(gid), "💣 BOMBING DAY is live, but there are no registered players.")
        schedule["last_started_event"] = event_id
        schedule["next_start"] = next_start + WEEKLY_BOMB_SECONDS
        schedule["event_id"] = int(schedule["next_start"])
        schedule["announcement_sent_for"] = None
        schedule["first_release_notice_sent"] = True
        _aura_save()

    # At the 24-hour deadline, unused bombs explode on their owners.
    for gid, group in list(AURA.get("groups", {}).items()):
        event = group.get("weekly_bomb_event") or {}
        if not event or event.get("closed") or now < float(event.get("ends_at", 0) or 0):
            continue
        for uid, status in list(event.get("participants", {}).items()):
            if status.get("used"):
                continue
            amount = -random.randint(200, 800)
            player = _ap(int(gid), int(uid))
            player["score"] = int(player.get("score", 0)) + amount
            player.setdefault("history", []).append({"time": now, "amount": amount,
                "reason": "Unused weekly bomb exploded on its owner", "actor": None})
            if player["score"] <= -100000:
                try:
                    member_status = await context.bot.get_chat_member(int(gid), int(uid))
                    if member_status.status not in ("creator", "administrator"):
                        await context.bot.ban_chat_member(int(gid), int(uid), until_date=int(now + 86400))
                except Exception as exc:
                    print(f"Weekly bomb auto-ban failed for {gid}/{uid}: {exc}")
            status["used"] = True
            status["self_exploded"] = True
            try:
                member = await context.bot.get_chat_member(int(gid), int(uid))
                name = member.user.full_name
            except Exception:
                name = f"Player {uid}"
            await _weekly_bomb_announce(context, int(gid),
                f"💥 {html_escape(name)} did not use their bomb. It exploded on them!\nAURA lost: {abs(amount)}")
        event["closed"] = True
        _aura_save()

async def weekly_bomb_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    chat = update.effective_chat
    actor = update.effective_user
    if not chat or chat.type not in ("group", "supergroup") or not actor:
        return
    group = _ag(chat.id)
    event = group.get("weekly_bomb_event") or {}
    try:
        event_id = int(query.data.split(":", 2)[1])
        target_token = query.data.split(":", 2)[2]
    except Exception:
        return await query.answer("Invalid bomb selection.", show_alert=True)
    if event.get("closed") or int(event.get("event_id", 0) or 0) != event_id or time.time() >= float(event.get("ends_at", 0) or 0):
        return await query.answer("This bombing event has ended.", show_alert=True)
    participants = event.get("participants", {})
    actor_status = participants.get(str(actor.id))
    if not actor_status:
        return await query.answer("You did not have a bomb in this event.", show_alert=True)
    if actor_status.get("used"):
        return await query.answer("You have already used your bomb.", show_alert=True)
    available = [uid for uid in participants if uid != str(actor.id)]
    if target_token == "random":
        if not available:
            return await query.answer("There is no other eligible target.", show_alert=True)
        target_id = int(random.choice(available))
    else:
        target_id = int(target_token)
        if str(target_id) not in participants:
            return await query.answer("That player is not part of this event.", show_alert=True)
        if target_id == actor.id:
            return await query.answer("Choose another player. Unused bombs explode on their owner.", show_alert=True)
    amount = -random.randint(200, 800)
    target = _ap(chat.id, target_id)
    target["score"] = int(target.get("score", 0)) + amount
    target.setdefault("history", []).append({"time": time.time(), "amount": amount,
        "reason": f"Weekly bomb used by {actor.full_name}", "actor": actor.id})
    if target["score"] <= -100000:
        try:
            member_status = await context.bot.get_chat_member(chat.id, target_id)
            if member_status.status not in ("creator", "administrator"):
                await context.bot.ban_chat_member(chat.id, target_id, until_date=int(time.time() + 86400))
        except Exception as exc:
            print(f"Weekly bomb auto-ban failed for {chat.id}/{target_id}: {exc}")
    actor_status["used"] = True
    actor_status["target_id"] = target_id
    actor_status["amount"] = amount
    _aura_save()
    await query.answer("Bomb activated!")
    try:
        member = await context.bot.get_chat_member(chat.id, target_id)
        target_name = member.user.full_name
    except Exception:
        target_name = f"Player {target_id}"
    await context.bot.send_message(chat_id=chat.id,
        text=f"💣 {html_escape(actor.full_name)} used a bomb against {html_escape(target_name)}!\n💥 {html_escape(target_name)} lost {abs(amount)} AURA.\nNew balance: {int(target['score']):,} AURA",
        parse_mode="HTML")

# ===================== END WEEKLY BOMBING DAY =====================

# ===================== END AURA ROULETTE =====================



# ======================= TEAM-UP FIGHT =======================
TEAMFIGHT_FILE = persistent_file("team_up_fight.json")
TEAMFIGHT_STATES = [
    ("blue", "up", "red", "up", "Blue attacks UP; Red dodges UP"),
    ("blue", "up", "red", "down", "Blue attacks UP; Red dodges DOWN"),
    ("blue", "down", "red", "up", "Blue attacks DOWN; Red dodges UP"),
    ("blue", "down", "red", "down", "Blue attacks DOWN; Red dodges DOWN"),
    ("red", "up", "blue", "up", "Red attacks UP; Blue dodges UP"),
    ("red", "up", "blue", "down", "Red attacks UP; Blue dodges DOWN"),
    ("red", "down", "blue", "up", "Red attacks DOWN; Blue dodges UP"),
    ("red", "down", "blue", "down", "Red attacks DOWN; Blue dodges DOWN"),
]
TEAMFIGHT_CONFIG = _load_json_dict(TEAMFIGHT_FILE, {})
TEAMFIGHT_CONFIG.setdefault("ready", False)
TEAMFIGHT_CONFIG.setdefault("animations", {})
TEAMFIGHT_CONFIG.setdefault("draft", None)
TEAMFIGHT_CONFIG.setdefault("groups", {})

def _teamfight_save():
    _save_json(TEAMFIGHT_FILE, TEAMFIGHT_CONFIG)

def _tf_group(chat_id):
    return TEAMFIGHT_CONFIG.setdefault("groups", {}).setdefault(str(chat_id), {"lobby": None, "quota": {}})

def _tf_name(player):
    return html_escape(str(player.get("name") or f"Player {player['id']}"))

def _tf_keyboard_join():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("Join TEAM-UP FIGHT", callback_data="tf:join")],
        [InlineKeyboardButton("❌ Close lobby", callback_data="tf:close")],
    ])

async def teamfight_setup(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.effective_chat or update.effective_chat.type != "private" or not await _aura_owner(update):
        return
    TEAMFIGHT_CONFIG["draft"] = {"owner_id": update.effective_user.id, "step": 0, "animations": {}}
    _teamfight_save()
    await update.effective_message.reply_text(
        "تنظیم انیمیشن‌های TEAM-UP FIGHT شروع شد. ۸ گیف را دقیقاً به ترتیب زیر بفرست:\n\n"
        "۱) آبی ضربه به بالا می‌زند؛ قرمز به بالا جاخالی می‌دهد.\n"
        "۲) آبی ضربه به بالا می‌زند؛ قرمز به پایین جاخالی می‌دهد.\n"
        "۳) آبی ضربه به پایین می‌زند؛ قرمز به بالا جاخالی می‌دهد.\n"
        "۴) آبی ضربه به پایین می‌زند؛ قرمز به پایین جاخالی می‌دهد.\n"
        "۵) قرمز ضربه به بالا می‌زند؛ آبی به بالا جاخالی می‌دهد.\n"
        "۶) قرمز ضربه به بالا می‌زند؛ آبی به پایین جاخالی می‌دهد.\n"
        "۷) قرمز ضربه به پایین می‌زند؛ آبی به بالا جاخالی می‌دهد.\n"
        "۸) قرمز ضربه به پایین می‌زند؛ آبی به پایین جاخالی می‌دهد.\n\n"
        "حالت اول را بفرست: آبی ضربه به بالا می‌زند؛ قرمز به بالا جاخالی می‌دهد.\n"
        "گیف‌های فعال قبلی تا تأیید نهایی تغییر نمی‌کنند."
    )

async def teamfight_setup_animation(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg, user, chat = update.effective_message, update.effective_user, update.effective_chat
    draft = TEAMFIGHT_CONFIG.get("draft")
    if not msg or not user or not chat or chat.type != "private" or not draft or int(draft.get("owner_id", 0)) != user.id or not await _aura_owner(update):
        return False
    if not msg.animation:
        return False
    step = int(draft.get("step", 0))
    if step < 0 or step >= 8:
        return False
    draft.setdefault("animations", {})[str(step)] = msg.animation.file_id
    draft["step"] = step + 1
    _teamfight_save()
    if draft["step"] < 8:
        persian_states = [
            "آبی ضربه به بالا می‌زند؛ قرمز به بالا جاخالی می‌دهد.",
            "آبی ضربه به بالا می‌زند؛ قرمز به پایین جاخالی می‌دهد.",
            "آبی ضربه به پایین می‌زند؛ قرمز به بالا جاخالی می‌دهد.",
            "آبی ضربه به پایین می‌زند؛ قرمز به پایین جاخالی می‌دهد.",
            "قرمز ضربه به بالا می‌زند؛ آبی به بالا جاخالی می‌دهد.",
            "قرمز ضربه به بالا می‌زند؛ آبی به پایین جاخالی می‌دهد.",
            "قرمز ضربه به پایین می‌زند؛ آبی به بالا جاخالی می‌دهد.",
            "قرمز ضربه به پایین می‌زند؛ آبی به پایین جاخالی می‌دهد.",
        ]
        await msg.reply_text(f"✅ گیف {step+1} از ۸ ذخیره شد.\n\nحالت بعدی ({step+2}/8): {persian_states[step+1]}")
        return True
    for i, state in enumerate(TEAMFIGHT_STATES):
        try:
            await context.bot.send_animation(chat_id=chat.id, animation=draft["animations"][str(i)], caption=f"{i+1}/8 — {state[4]}")
        except Exception as exc:
            await msg.reply_text(f"Could not preview GIF {i+1}: {exc}. Existing active GIFs are unchanged.")
            return True
    kb = InlineKeyboardMarkup([[InlineKeyboardButton("✅ Confirm and activate", callback_data="tfsetup:confirm"), InlineKeyboardButton("❌ Cancel", callback_data="tfsetup:cancel")]])
    await msg.reply_text("All 8 GIFs received and previewed in order. Confirm to activate them.", reply_markup=kb)
    return True

async def teamfight_setup_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    if not update.effective_chat or update.effective_chat.type != "private" or not await _aura_owner(update):
        return await q.edit_message_text("Only the bot owner can confirm these GIFs.")
    draft = TEAMFIGHT_CONFIG.get("draft") or {}
    if int(draft.get("owner_id", 0)) != update.effective_user.id:
        return await q.edit_message_text("This setup does not belong to you.")
    if q.data == "tfsetup:confirm":
        if len(draft.get("animations", {})) != 8:
            return await q.edit_message_text("Setup is incomplete. Run /teamfight_setup again.")
        TEAMFIGHT_CONFIG["animations"] = dict(draft["animations"])
        TEAMFIGHT_CONFIG["ready"] = True
        TEAMFIGHT_CONFIG["draft"] = None
        _teamfight_save()
        return await q.edit_message_text("✅ TEAM-UP FIGHT animations are now active. The event can be started in a group.")
    TEAMFIGHT_CONFIG["draft"] = None
    _teamfight_save()
    await q.edit_message_text("Setup cancelled. Previous active animations were kept.")

async def teamfight_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat, user, msg = update.effective_chat, update.effective_user, update.effective_message
    if not chat or chat.type not in ("group", "supergroup"):
        return
    if not TEAMFIGHT_CONFIG.get("ready") or len(TEAMFIGHT_CONFIG.get("animations", {})) != 8:
        return await msg.reply_text("TEAM-UP FIGHT is not configured yet. The bot owner must finish /teamfight_setup in private chat.")
    if not _ag(chat.id).get("enabled"):
        return await msg.reply_text("AURA must be active in this group first.")
    g = _tf_group(chat.id)
    if _pg(chat.id).get("lobby") or g.get("lobby") or g.get("negative_lobby") or g.get("negative_match"):
        return await msg.reply_text("Another AURA fight or lobby is already active in this group.")
    g["lobby"] = {"status": "joining", "players": [], "chat_id": chat.id,
                  "created": time.time(), "creator_id": user.id, "lobby_message_id": None}
    _teamfight_save()
    lobby_message = await msg.reply_text(
        "⚔️ TEAM-UP FIGHT\nFour registered AURA players are needed. The lobby closes in 3 minutes if it is not full. Each player has 3 match entries per rolling 24 hours.",
        reply_markup=_tf_keyboard_join()
    )
    g["lobby"]["lobby_message_id"] = lobby_message.message_id
    _teamfight_save()

async def _tf_begin_pairing(context, chat_id, lobby):
    players = lobby["players"]
    first = players[0]
    candidates = players[1:]
    lobby["status"] = "choose_partner"
    lobby["chooser"] = first["id"]
    lobby["partner_candidates"] = [p["id"] for p in candidates]
    _teamfight_save()
    rows = [[InlineKeyboardButton(p["name"], callback_data=f"tf:pick:{p['id']}")] for p in candidates]
    await context.bot.send_message(chat_id, f"{first['name']}, choose your teammate. They must confirm.", reply_markup=InlineKeyboardMarkup(rows))

async def _tf_start_match(context, chat_id, lobby, blue, red):
    now = time.time()
    quota = _tf_group(chat_id)["quota"]
    for p in lobby["players"]:
        entries = [float(t) for t in quota.get(str(p["id"]), []) if now - float(t) < 86400]
        if len(entries) >= 3:
            await context.bot.send_message(chat_id, f"{p['name']} has used all 3 TEAM-UP FIGHT entries in the last 24 hours. Lobby cancelled; no quota was consumed.")
            _tf_group(chat_id)["lobby"] = None
            _teamfight_save()
            return
    for p in lobby["players"]:
        quota.setdefault(str(p["id"]), []).append(now)
    lobby.update({"status": "match", "blue": blue, "red": red, "round": 1, "team_score": {"blue": 0, "red": 0}, "history": [], "current": None})
    _teamfight_save()
    await context.bot.send_message(chat_id,
        "🔵 BLUE TEAM\n" + " & ".join(p["name"] for p in blue) +
        "\n\n🔴 RED TEAM\n" + " & ".join(p["name"] for p in red) +
        "\n\nThe teams are locked. Round 1 begins!"
    )
    await _tf_begin_round(context, chat_id, lobby)

async def _tf_begin_round(context, chat_id, lobby):
    rnd = int(lobby["round"])
    if rnd in (1, 2):
        blue = lobby["blue"][rnd-1]
        red = lobby["red"][rnd-1]
    else:
        blue, red = lobby["round3_pair"]
    attacker_color = random.choice(["blue", "red"])
    attacker = blue if attacker_color == "blue" else red
    defender = red if attacker_color == "blue" else blue
    duel_id = f"{int(time.time()*1000)}-{random.randint(100,999)}"
    lobby["current"] = {"id": duel_id, "blue": blue, "red": red, "attacker": attacker, "defender": defender,
                        "attacker_color": attacker_color, "defender_color": "red" if attacker_color == "blue" else "blue",
                        "choices": {}, "deadline": time.time()+10}
    _teamfight_save()
    role = "ATTACKER — choose the attack direction" if attacker_color == "blue" else "DEFENDER — choose the dodge direction"
    other_role = "DEFENDER — choose the dodge direction" if attacker_color == "blue" else "ATTACKER — choose the attack direction"
    await context.bot.send_message(chat_id,
        f"🥊 ROUND {rnd}\n🔵 {lobby['current']['blue']['name']} vs 🔴 {lobby['current']['red']['name']}\n\n"
        f"{attacker['name']}: {role}\n{defender['name']}: {other_role}\n\nBoth players have 10 seconds. Your choice is private and will not be shown in the group.",
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬆️ UP", callback_data=f"tfmove:{duel_id}:up"), InlineKeyboardButton("⬇️ DOWN", callback_data=f"tfmove:{duel_id}:down")]])
    )

async def _tf_finish_duel(context, chat_id, lobby):
    duel = lobby.get("current")
    if not duel or duel.get("resolved"):
        return
    duel["resolved"] = True
    a, d = duel["attacker"], duel["defender"]
    ac, dc = duel["choices"].get(str(a["id"])), duel["choices"].get(str(d["id"]))
    winner = None
    if ac and not dc:
        winner = a
        why = f"{d['name']} did not choose in time."
    elif dc and not ac:
        winner = d
        why = f"{a['name']} did not choose in time."
    elif not ac and not dc:
        why = "Neither player chose within 10 seconds. This duel is a draw."
    elif ac == dc:
        winner = a
        why = f"Same direction ({ac.upper()}) — the attack connected!"
    else:
        winner = d
        why = f"Different directions — the defender dodged successfully!"
    if winner:
        winning_color = duel["attacker_color"] if winner["id"] == a["id"] else duel["defender_color"]
        lobby["team_score"][winning_color] += 1
        lobby["history"].append({"blue_id": duel["blue"]["id"], "red_id": duel["red"]["id"], "winner_id": winner["id"], "winner_color": winning_color})
        result = f"🏆 Duel winner: {winner['name']} ({winning_color.upper()} TEAM)."
    else:
        lobby["history"].append({"blue_id": duel["blue"]["id"], "red_id": duel["red"]["id"], "winner_id": None, "winner_color": None})
        result = "No point awarded."
    # Choose the matching one of the eight configured animations.
    attacker_color = duel["attacker_color"]
    attacker_dir = ac or "up"
    defender_dir = dc or ("down" if attacker_dir == "up" else "up")
    idx = next(i for i,s in enumerate(TEAMFIGHT_STATES) if s[0] == attacker_color and s[1] == attacker_dir and s[2] == duel["defender_color"] and s[3] == defender_dir)
    _teamfight_save()
    if ac and dc:
        await context.bot.send_animation(chat_id, TEAMFIGHT_CONFIG["animations"][str(idx)], caption=f"{why}\n{result}")
    if int(lobby["round"]) < 2:
        lobby["round"] = 2
        _teamfight_save()
        return await _tf_begin_round(context, chat_id, lobby)
    if int(lobby["round"]) == 2:
        scores = lobby["team_score"]
        if scores["blue"] != scores["red"]:
            return await _tf_end_match(context, chat_id, lobby, "blue" if scores["blue"] > scores["red"] else "red")
        # Decider is the winners of the two previous individual duels.
        winners = {h["winner_color"]: h for h in lobby["history"] if h.get("winner_id") is not None}
        if "blue" not in winners or "red" not in winners:
            return await _tf_end_match(context, chat_id, lobby, None)
        blue_player = next(p for p in lobby["blue"] if p["id"] == winners["blue"]["winner_id"])
        red_player = next(p for p in lobby["red"] if p["id"] == winners["red"]["winner_id"])
        lobby["round"] = 3
        lobby["round3_pair"] = [blue_player, red_player]
        _teamfight_save()
        await context.bot.send_message(chat_id, f"⚖️ Match tied {scores['blue']}–{scores['red']}! The two individual duel winners face each other: {blue_player['name']} (Blue) vs {red_player['name']} (Red).")
        return await _tf_begin_round(context, chat_id, lobby)
    # Third duel decides the match.
    if winner:
        winning_color = "blue" if winner["id"] == duel["blue"]["id"] else "red"
        return await _tf_end_match(context, chat_id, lobby, winning_color)
    return await _tf_end_match(context, chat_id, lobby, None)

async def _tf_end_match(context, chat_id, lobby, winner_color):
    if winner_color:
        loser_color = "red" if winner_color == "blue" else "blue"
        for p in lobby[winner_color]:
            await _aura_apply_score(context, chat_id, p["id"], 200, "TEAM-UP FIGHT victory")
        for p in lobby[loser_color]:
            await _aura_apply_score(context, chat_id, p["id"], -200, "TEAM-UP FIGHT defeat")
        text = f"🏆 {winner_color.upper()} TEAM WINS TEAM-UP FIGHT!\nEach winning player: +200 AURA. Each losing player: −200 AURA."
    else:
        text = "🤝 TEAM-UP FIGHT ends in a draw. No AURA changes."
    _tf_group(chat_id)["lobby"] = None
    _teamfight_save()
    await context.bot.send_message(chat_id, text)

async def teamfight_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    data = q.data or ""
    chat = update.effective_chat
    user = update.effective_user
    if data.startswith("tfmove:"):
        parts = data.split(":")
        if len(parts) != 3 or not chat:
            return await q.answer("Invalid move.", show_alert=True)
        lobby = _tf_group(chat.id).get("lobby")
        duel = lobby.get("current") if lobby and lobby.get("status") == "match" else None
        if not duel or duel.get("id") != parts[1] or time.time() > float(duel.get("deadline", 0)):
            return await q.answer("Time is up or this duel has ended.", show_alert=True)
        if user.id not in (duel["attacker"]["id"], duel["defender"]["id"]):
            return await q.answer("Only the two fighters can choose.", show_alert=True)
        if str(user.id) in duel["choices"]:
            return await q.answer("Your move is already locked.", show_alert=True)
        if parts[2] not in ("up", "down"):
            return await q.answer("Invalid direction.", show_alert=True)
        duel["choices"][str(user.id)] = parts[2]
        _teamfight_save()
        await q.answer("Your move has been registered privately.")
        if len(duel["choices"]) == 2:
            await _tf_finish_duel(context, chat.id, lobby)
        return
    if not chat or chat.type not in ("group", "supergroup"):
        return await q.answer("Use this button in the group.", show_alert=True)
    lobby = _tf_group(chat.id).get("lobby")
    if not lobby:
        return await q.answer("There is no active TEAM-UP FIGHT lobby.", show_alert=True)
    if data == "tf:close":
        if lobby.get("status") != "joining":
            return await q.answer("This lobby can no longer be closed.", show_alert=True)
        allowed = int(lobby.get("creator_id", 0)) == user.id
        if not allowed:
            try:
                member = await context.bot.get_chat_member(chat.id, user.id)
                allowed = member.status == "creator"
            except Exception:
                allowed = False
        if not allowed:
            return await q.answer("Only the lobby creator or group owner can close it.", show_alert=True)
        message_id = lobby.get("lobby_message_id")
        _tf_group(chat.id)["lobby"] = None
        _teamfight_save()
        await q.answer("Lobby closed.")
        if message_id:
            try:
                await context.bot.delete_message(chat.id, int(message_id))
            except Exception as exc:
                print(f"TEAM-UP FIGHT lobby delete failed: {exc}")
        return
    if data == "tf:join":
        if lobby.get("status") != "joining":
            return await q.answer("The joining phase has ended.", show_alert=True)
        if not _ap(chat.id, user.id).get("joined"):
            return await q.answer("Join AURA first with /join.", show_alert=True)
        if any(int(p["id"]) == user.id for p in lobby["players"]):
            return await q.answer("You are already in this lobby.", show_alert=True)
        if len(lobby["players"]) >= 4:
            return await q.answer("The lobby is full.", show_alert=True)
        try:
            member = await context.bot.get_chat_member(chat.id, user.id)
            name = member.user.full_name
        except Exception:
            name = user.full_name
        lobby["players"].append({"id": user.id, "name": name})
        _teamfight_save()
        await q.answer("You joined TEAM-UP FIGHT.")
        await context.bot.send_message(chat.id, f"{name} joined ({len(lobby['players'])}/4).")
        if len(lobby["players"]) == 4:
            lobby_message_id = lobby.get("lobby_message_id")
            if lobby_message_id:
                try: await context.bot.delete_message(chat.id, int(lobby_message_id))
                except Exception: pass
            await _tf_begin_pairing(context, chat.id, lobby)
        return
    if data.startswith("tf:pick:"):
        if lobby.get("status") != "choose_partner" or int(lobby.get("chooser", 0)) != user.id:
            return await q.answer("You cannot choose a teammate now.", show_alert=True)
        try: partner_id = int(data.rsplit(":",1)[1])
        except ValueError: return await q.answer("Invalid player.", show_alert=True)
        if partner_id not in lobby.get("partner_candidates", []):
            return await q.answer("That player is not available.", show_alert=True)
        lobby["pending_pair"] = [user.id, partner_id]
        lobby["status"] = "confirm_partner"
        _teamfight_save()
        partner = next(p for p in lobby["players"] if p["id"] == partner_id)
        await q.answer("Teammate request sent.")
        return await context.bot.send_message(chat.id, f"{partner['name']}, {user.full_name} chose you as teammate. Confirm?", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("✅ Confirm teammate", callback_data="tf:confirm_partner"), InlineKeyboardButton("❌ Decline", callback_data="tf:decline_partner")]]))
    if data in ("tf:confirm_partner", "tf:decline_partner"):
        pair = lobby.get("pending_pair") or []
        if lobby.get("status") != "confirm_partner" or len(pair) != 2 or user.id != pair[1]:
            return await q.answer("This confirmation is not for you.", show_alert=True)
        await q.answer()
        if data.endswith("decline_partner"):
            lobby["status"] = "choose_partner"
            lobby.pop("pending_pair", None)
            _teamfight_save()
            rows = [[InlineKeyboardButton(p["name"], callback_data=f"tf:pick:{p['id']}")] for p in lobby["players"] if p["id"] != pair[0]]
            return await context.bot.send_message(chat.id, "The teammate request was declined. Choose another player.", reply_markup=InlineKeyboardMarkup(rows))
        remaining = [p for p in lobby["players"] if p["id"] not in pair]
        if len(remaining) != 2:
            _tf_group(chat.id)["lobby"] = None
            _teamfight_save()
            return await context.bot.send_message(chat.id, "Could not finalize teams. Lobby cancelled.")
        lobby["status"] = "confirm_remaining"
        lobby["first_pair"] = pair
        lobby["remaining_pair"] = [p["id"] for p in remaining]
        _teamfight_save()
        return await context.bot.send_message(chat.id,
            f"{remaining[0]['name']} and {remaining[1]['name']} are the remaining pair. {remaining[0]['name']}, confirm {remaining[1]['name']} as your teammate.",
            reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("✅ Confirm teammate", callback_data="tf:confirm_remaining"), InlineKeyboardButton("❌ Cancel", callback_data="tf:decline_remaining")]]))
    if data in ("tf:confirm_remaining", "tf:decline_remaining"):
        pair = lobby.get("remaining_pair") or []
        if lobby.get("status") != "confirm_remaining" or len(pair) != 2 or user.id != pair[0]:
            return await q.answer("This confirmation is not for you.", show_alert=True)
        await q.answer()
        if data == "tf:decline_remaining":
            _tf_group(chat.id)["lobby"] = None
            _teamfight_save()
            return await context.bot.send_message(chat.id, "TEAM-UP FIGHT lobby cancelled because the second team was not confirmed. No quota was consumed.")
        first_pair = lobby["first_pair"]
        p1, p2 = [next(p for p in lobby["players"] if p["id"] == pid) for pid in first_pair]
        remaining = [next(p for p in lobby["players"] if p["id"] == pid) for pid in pair]
        blue, red = ([p1,p2], remaining) if random.choice([True,False]) else (remaining, [p1,p2])
        quota = _tf_group(chat.id)["quota"]
        now = time.time()
        exhausted = [p["name"] for p in lobby["players"] if len([t for t in quota.get(str(p["id"]),[]) if now-float(t)<86400]) >= 3]
        if exhausted:
            _tf_group(chat.id)["lobby"] = None
            _teamfight_save()
            return await context.bot.send_message(chat.id, "Lobby cancelled. These players have used all 3 matches in the last 24 hours: " + ", ".join(exhausted))
        return await _tf_start_match(context, chat.id, lobby, blue, red)
    return await q.answer("Unknown action.", show_alert=True)

# ======================= NEGATIVE AURA FIGHT =======================
async def negative_fight_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat, user, msg = update.effective_chat, update.effective_user, update.effective_message
    if not chat or chat.type not in ("group", "supergroup") or not user or not msg:
        return
    if not TEAMFIGHT_CONFIG.get("ready") or len(TEAMFIGHT_CONFIG.get("animations", {})) != 8:
        return await msg.reply_text("Negative Aura Fight is unavailable until TEAM-UP FIGHT animations are configured.")
    group = _ag(chat.id)
    player = group.get("players", {}).get(str(user.id))
    if not player or not player.get("joined"):
        return await msg.reply_text("Join AURA first with /join.")
    if int(player.get("score", 0)) >= 0:
        return await msg.reply_text("Only players with negative AURA can enter this fight.")
    state = _tf_group(chat.id)
    if _pg(chat.id).get("lobby") or state.get("lobby") or state.get("negative_lobby") or state.get("negative_match"):
        return await msg.reply_text("Another AURA fight or lobby is already active in this group.")
    cooldowns = state.setdefault("negative_cooldown", {})
    remaining = 86400 - (time.time() - float(cooldowns.get(str(user.id), 0) or 0))
    if remaining > 0:
        h, rem = divmod(int(remaining), 3600)
        m = rem // 60
        return await msg.reply_text(f"You can fight again in {h}h {m}m.")
    existing = state.get("negative_lobby")
    if existing:
        return await msg.reply_text("A Negative Aura Fight challenge is already waiting in this group.")
    state["negative_lobby"] = {"creator_id": user.id, "creator_name": user.full_name,
                               "created": time.time(), "message_id": None}
    _teamfight_save()
    kb = InlineKeyboardMarkup([[InlineKeyboardButton("⚔️ Accept Negative Fight", callback_data="nf:join")], [InlineKeyboardButton("❌ Close lobby", callback_data="nf:close")]])
    posted = await msg.reply_text(
        f"⚔️ NEGATIVE AURA FIGHT\n{html_escape(user.full_name)} is looking for another negative-AURA player.\nOnly players with negative AURA can accept.",
        reply_markup=kb, parse_mode="HTML"
    )
    state["negative_lobby"]["message_id"] = posted.message_id
    _teamfight_save()

async def _negative_fight_begin(context, chat_id, first, second):
    state = _tf_group(chat_id)
    duel_id = f"nf-{int(time.time()*1000)}-{random.randint(100,999)}"
    blue, red = (first, second) if random.choice([True, False]) else (second, first)
    attacker_color = random.choice(["blue", "red"])
    attacker = blue if attacker_color == "blue" else red
    defender = red if attacker_color == "blue" else blue
    duel = {"id": duel_id, "blue": blue, "red": red, "attacker": attacker, "defender": defender,
            "attacker_color": attacker_color, "defender_color": "red" if attacker_color == "blue" else "blue",
            "choices": {}, "deadline": time.time()+10}
    state["negative_match"] = duel
    _teamfight_save()
    role_a = "ATTACKER — choose the attack direction" if attacker_color == "blue" else "DEFENDER — choose the dodge direction"
    role_d = "DEFENDER — choose the dodge direction" if attacker_color == "blue" else "ATTACKER — choose the attack direction"
    await context.bot.send_message(chat_id,
        f"⚔️ NEGATIVE AURA FIGHT\n🔵 {html_escape(blue['name'])} (Blue) vs 🔴 {html_escape(red['name'])} (Red)\n\n"
        f"{html_escape(attacker['name'])}: {role_a}\n{html_escape(defender['name'])}: {role_d}\n\n"
        "Both players have 10 seconds. Choose privately.",
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("⬆️ UP", callback_data=f"nfmove:{duel_id}:up"), InlineKeyboardButton("⬇️ DOWN", callback_data=f"nfmove:{duel_id}:down")]]),
        parse_mode="HTML"
    )

async def negative_fight_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    chat, user = update.effective_chat, update.effective_user
    data = q.data or ""
    if not chat or chat.type not in ("group", "supergroup") or not user:
        return await q.answer("Use this button in the group.", show_alert=True)
    state = _tf_group(chat.id)
    if data == "nf:close":
        waiting = state.get("negative_lobby")
        if not waiting: return await q.answer("Lobby closed.", show_alert=True)
        allowed = int(waiting["creator_id"]) == user.id
        if not allowed:
            try: allowed = (await context.bot.get_chat_member(chat.id, user.id)).status == "creator"
            except Exception: pass
        if not allowed: return await q.answer("Only the creator can close this lobby.", show_alert=True)
        state["negative_lobby"] = None
        _teamfight_save()
        await q.answer("Lobby closed.")
        try: await q.delete_message()
        except Exception: pass
        return
    if data == "nf:join":
        waiting = state.get("negative_lobby")
        if not waiting:
            return await q.answer("This challenge is no longer available.", show_alert=True)
        if int(waiting["creator_id"]) == user.id:
            return await q.answer("You cannot fight yourself.", show_alert=True)
        group = _ag(chat.id)
        first_profile = group.get("players", {}).get(str(waiting["creator_id"]))
        second_profile = group.get("players", {}).get(str(user.id))
        if not first_profile or not first_profile.get("joined") or not second_profile or not second_profile.get("joined"):
            return await q.answer("Both players must be registered in AURA.", show_alert=True)
        if int(first_profile.get("score", 0)) >= 0 or int(second_profile.get("score", 0)) >= 0:
            return await q.answer("Both players must have negative AURA.", show_alert=True)
        cooldowns = state.setdefault("negative_cooldown", {})
        now = time.time()
        for uid in (int(waiting["creator_id"]), user.id):
            left = 86400 - (now - float(cooldowns.get(str(uid), 0) or 0))
            if left > 0:
                return await q.answer("One of the players is still on the 24-hour cooldown.", show_alert=True)
        first = {"id": int(waiting["creator_id"]), "name": str(waiting["creator_name"])}
        try:
            member = await context.bot.get_chat_member(chat.id, user.id)
            second_name = member.user.full_name
        except Exception:
            second_name = user.full_name
        second = {"id": user.id, "name": second_name}
        message_id = waiting.get("message_id")
        state["negative_lobby"] = None
        _teamfight_save()
        await q.answer("Fight accepted!")
        if message_id:
            try: await context.bot.delete_message(chat.id, int(message_id))
            except Exception: pass
        return await _negative_fight_begin(context, chat.id, first, second)
    if data.startswith("nfmove:"):
        parts = data.split(":")
        duel = state.get("negative_match")
        if len(parts) != 3 or not duel or duel.get("id") != parts[1] or time.time() > float(duel.get("deadline", 0)):
            return await q.answer("Time is up or this fight has ended.", show_alert=True)
        if user.id not in (duel["attacker"]["id"], duel["defender"]["id"]):
            return await q.answer("Only the two fighters can choose.", show_alert=True)
        if str(user.id) in duel["choices"]:
            return await q.answer("Your move is already locked.", show_alert=True)
        if parts[2] not in ("up", "down"):
            return await q.answer("Invalid direction.", show_alert=True)
        duel["choices"][str(user.id)] = parts[2]
        _teamfight_save()
        await q.answer("Your move has been registered privately.")
        if len(duel["choices"]) == 2:
            await _negative_fight_finish(context, chat.id, state)
        return

async def _negative_fight_finish(context, chat_id, state):
    duel = state.get("negative_match")
    if not duel or duel.get("resolved"):
        return
    duel["resolved"] = True
    attacker, defender = duel["attacker"], duel["defender"]
    ac = duel["choices"].get(str(attacker["id"]))
    dc = duel["choices"].get(str(defender["id"]))
    winner = None
    if ac and not dc: winner = attacker; why = f"{defender['name']} did not choose in time."
    elif dc and not ac: winner = defender; why = f"{attacker['name']} did not choose in time."
    elif not ac and not dc: why = "Neither player chose in time. The fight is a draw."
    elif ac == dc: winner = attacker; why = f"Same direction ({ac.upper()}) — the attack connected!"
    else: winner = defender; why = "Different directions — the defender dodged successfully!"
    ac_dir = ac or "up"
    dc_dir = dc or ("down" if ac_dir == "up" else "up")
    idx = next(i for i, item in enumerate(TEAMFIGHT_STATES) if item[0] == duel["attacker_color"] and item[1] == ac_dir and item[2] == duel["defender_color"] and item[3] == dc_dir)
    if ac and dc:
        await context.bot.send_animation(chat_id, TEAMFIGHT_CONFIG["animations"][str(idx)], caption=why)
    now = time.time()
    cooldowns = state.setdefault("negative_cooldown", {})
    for uid in (attacker["id"], defender["id"]): cooldowns[str(uid)] = now
    if winner:
        winning_profile = _ap(chat_id, winner["id"])
        current = int(winning_profile.get("score", 0))
        winning_profile["score"] = 10
        winning_profile.setdefault("history", []).append({
            "time": now, "amount": 10-current,
            "reason": "Negative Aura Fight victory", "actor": None
        })
        _aura_save()
        result = f"🏆 {html_escape(winner['name'])} wins and is now at +10 AURA! The loser keeps their current score."
    else:
        result = "🤝 The fight is a draw. Neither player's AURA changes. Both players must wait 24 hours before trying again."
    state["negative_match"] = None
    _teamfight_save()
    await context.bot.send_message(chat_id, result, parse_mode="HTML")

# ======================= END NEGATIVE AURA FIGHT =======================

async def teamfight_timeout_tick(context: ContextTypes.DEFAULT_TYPE):
    now = time.time()
    for chat_id, group in list(TEAMFIGHT_CONFIG.get("groups", {}).items()):
        waiting = group.get("negative_lobby")
        if waiting and now - float(waiting.get("created", now)) >= 180:
            group["negative_lobby"] = None
            _teamfight_save()
            if waiting.get("message_id"):
                try: await context.bot.delete_message(int(chat_id), int(waiting["message_id"]))
                except Exception: pass
        lobby = group.get("lobby")
        if lobby and lobby.get("status") == "joining" and now - float(lobby.get("created", now)) >= 180 and len(lobby.get("players", [])) < 4:
            message_id = lobby.get("lobby_message_id")
            group["lobby"] = None
            _teamfight_save()
            lobby = None
            if message_id:
                try: await context.bot.delete_message(int(chat_id), int(message_id))
                except Exception as exc: print(f"TEAM-UP FIGHT expired lobby delete failed: {exc}")
        duel = lobby.get("current") if lobby and lobby.get("status") == "match" else None
        if duel and not duel.get("resolved") and now >= float(duel.get("deadline", 0)):
            try:
                await _tf_finish_duel(context, int(chat_id), lobby)
            except Exception as exc:
                print(f"TEAM-UP FIGHT timeout error: {exc}")
        negative_duel = group.get("negative_match")
        if negative_duel and not negative_duel.get("resolved") and now >= float(negative_duel.get("deadline", 0)):
            try: await _negative_fight_finish(context, int(chat_id), group)
            except Exception as exc: print(f"Negative Aura Fight timeout error: {exc}")

# ======================= END TEAM-UP FIGHT =======================



# ======================= OWNER CONTROLS & GIFT SYSTEMS =======================
GIFT_STATE_FILE = persistent_file("aura_gift_system.json")
GIFT_STATE = _load_json_dict(GIFT_STATE_FILE, {"campaigns": {}, "mass_drafts": {}, "box_draft": None, "next_id": 1})
GIFT_STATE.setdefault("campaigns", {})
GIFT_STATE.setdefault("mass_drafts", {})
GIFT_STATE.setdefault("box_draft", None)
GIFT_STATE.setdefault("next_id", 1)

def _gift_save():
    _save_json(GIFT_STATE_FILE, GIFT_STATE)

def _gift_owner(update):
    return bool(update.effective_user and (update.effective_user.username or "").lower() in [x.lower() for x in VIP_USERS])

def _gift_keyboard(rows):
    return InlineKeyboardMarkup([[InlineKeyboardButton(label, callback_data=data) for label, data in row] for row in rows])

async def manual_aura_on(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.effective_chat or update.effective_chat.type != "private" or not _gift_owner(update): return
    AURA["manual_adjustment_enabled"] = True; _aura_save()
    await update.effective_message.reply_text("Manual Aura adjustment enabled.")

async def manual_aura_off(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.effective_chat or update.effective_chat.type != "private" or not _gift_owner(update): return
    AURA["manual_adjustment_enabled"] = False; _aura_save()
    await update.effective_message.reply_text("Manual Aura adjustment disabled.")

async def giftbox_start_phrase(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg, chat = update.effective_message, update.effective_chat
    if not msg or not chat or chat.type != "private" or not _gift_owner(update):
        return
    if (msg.text or "").strip() != "ارسال جعبه کادو به بازیکنان":
        return
    GIFT_STATE["box_draft"] = {"owner_id": update.effective_user.id, "step": "occasion"}
    _gift_save()
    await msg.reply_text("Enter the gift-box title / occasion (for example: New Year Gift).")

async def gift_owner_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg, chat, user = update.effective_message, update.effective_chat, update.effective_user
    if not msg or not chat or chat.type != "private" or not user or not _gift_owner(update):
        return
    text_value = (msg.text or "").strip()
    if text_value == "ارسال جعبه کادو به بازیکنان":
        return
    draft = GIFT_STATE.get("box_draft")
    if draft and int(draft.get("owner_id", 0)) == user.id and draft.get("step") == "occasion" and text_value:
        draft["occasion"] = text_value[:100]
        draft["step"] = "caption"
        return await msg.reply_text("Now enter the caption that will appear under the gift-box title.")
    if draft and int(draft.get("owner_id", 0)) == user.id and draft.get("step") == "caption" and text_value:
        draft["caption"] = text_value[:1000]
        draft["step"] = "target"
        active = [(gid, g) for gid, g in AURA.get("groups", {}).items() if g.get("enabled")]
        rows = [[("All active AURA groups", "gb:all")]]
        for gid, group in active[:50]:
            try: group_title = (await context.bot.get_chat(int(gid))).title or gid
            except Exception: group_title = gid
            rows.append([(str(group_title)[:50], f"gb:group:{gid}")])
        rows.append([("Cancel", "gb:cancel")])
        return await msg.reply_text("Where should the gift boxes be sent?", reply_markup=_gift_keyboard(rows))

    md = GIFT_STATE.get("mass_drafts", {}).get(str(user.id))
    if not md:
        return
    step = md.get("step")
    if step == "reward_value" and text_value:
        try: value = int(text_value.replace(",", ""))
        except ValueError: return await msg.reply_text("Please enter a whole number.")
        if value <= 0 or value > 1000000: return await msg.reply_text("Enter a value between 1 and 1,000,000.")
        md["value"] = value; md["step"] = "occasion"
        return await msg.reply_text("Enter the occasion / title.")
    if step == "occasion" and text_value:
        md["occasion"] = text_value[:100]; md["step"] = "media_choice"
        return await msg.reply_text("Choose announcement content.", reply_markup=_gift_keyboard([[('Text only','mg:media:text'),('Photo','mg:media:photo')],[('GIF','mg:media:animation'),('Video','mg:media:video')],[('Cancel','mg:cancel')]]))
    if step == "caption" and text_value:
        md["caption"] = text_value[:1000]; md["step"] = "target"
        return await _mass_target_prompt(msg, md, context)
    if step == "text_content" and text_value:
        md["caption"] = text_value[:1000]; md["step"] = "target"
        return await _mass_target_prompt(msg, md, context)
    if step == "media_upload":
        file_id = None
        if md.get("media_type") == "photo" and msg.photo: file_id = msg.photo[-1].file_id
        elif md.get("media_type") == "animation" and msg.animation: file_id = msg.animation.file_id
        elif md.get("media_type") == "video" and msg.video: file_id = msg.video.file_id
        if not file_id: return await msg.reply_text("Please send the selected media type, or use /mass_gift to restart.")
        md["file_id"] = file_id; md["step"] = "caption"
        return await msg.reply_text("Media received. Now send the caption text.")

async def _mass_target_prompt(msg, md, context):
    active = [(gid, g) for gid, g in AURA.get("groups", {}).items() if g.get("enabled")]
    rows = [[("All active AURA groups", "mg:target:all")]]
    for gid, group in active[:50]:
        try: group_title = (await context.bot.get_chat(int(gid))).title or gid
        except Exception: group_title = gid
        rows.append([(str(group_title)[:50], f"mg:target:{gid}")])
    rows.append([("Cancel", "mg:cancel")])
    await msg.reply_text("Choose the target group(s).", reply_markup=_gift_keyboard(rows))

async def mass_gift_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.effective_chat or update.effective_chat.type != "private" or not _gift_owner(update): return
    GIFT_STATE["mass_drafts"][str(update.effective_user.id)] = {"owner_id": update.effective_user.id, "step": "reward_type"}
    _gift_save()
    await update.effective_message.reply_text("Choose the reward for every registered player.", reply_markup=_gift_keyboard([[('AURA points','mg:type:aura'),('Roulette credits','mg:type:roulette')],[('Standard bombs','mg:type:bomb'),('Super bombs','mg:type:superbomb')],[('Theft cards','mg:type:theft'),('Cancel','mg:cancel')]]))

async def gift_media_send(context, chat_id, media_type, file_id, caption, keyboard=None):
    if media_type == "photo": return await context.bot.send_photo(chat_id, file_id, caption=caption, reply_markup=keyboard)
    if media_type == "animation": return await context.bot.send_animation(chat_id, file_id, caption=caption, reply_markup=keyboard)
    if media_type == "video": return await context.bot.send_video(chat_id, file_id, caption=caption, reply_markup=keyboard)
    return await context.bot.send_message(chat_id, caption, reply_markup=keyboard)

async def _gift_apply_reward(context, chat_id, user_id, reward):
    profile = _ap(chat_id, user_id)
    profile.setdefault("gift_inventory", {"bomb": 0, "superbomb": 0, "theft": {}, "roulette": 0})
    inv = profile["gift_inventory"]
    kind, value, quantity = reward.get("type"), int(reward.get("value", 0)), int(reward.get("quantity", 1))
    if kind == "aura":
        await _aura_apply_score(context, chat_id, user_id, value * quantity, "Mass gift", None)
    elif kind == "roulette": inv["roulette"] = int(inv.get("roulette", 0)) + value * quantity
    elif kind in ("bomb", "superbomb"): inv[kind] = int(inv.get(kind, 0)) + value * quantity
    elif kind == "theft":
        key = str(value); inv.setdefault("theft", {})[key] = int(inv.setdefault("theft", {}).get(key, 0)) + quantity
    _aura_save()

async def gift_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    if not q: return
    data = q.data or ""
    user_id = q.from_user.id
    if data.startswith("gb:"):
        draft = GIFT_STATE.get("box_draft")
        if not draft or int(draft.get("owner_id", 0)) != user_id:
            return await q.answer("This setup is not yours.", show_alert=True)
        if data == "gb:cancel":
            GIFT_STATE["box_draft"] = None; _gift_save(); return await q.edit_message_text("Gift-box setup cancelled.")
        if data == "gb:all": gids = [gid for gid,g in AURA.get("groups",{}).items() if g.get("enabled")]
        elif data.startswith("gb:group:"): gids = [data.split(":",2)[2]]
        else: return await q.answer()
        if not gids: return await q.answer("No active AURA groups found.", show_alert=True)
        cid = str(GIFT_STATE["next_id"]); GIFT_STATE["next_id"] += 1
        GIFT_STATE["campaigns"][cid] = {"kind":"box", "title":draft.get("occasion","Gift Box"), "caption":draft.get("caption", ""), "groups":gids, "claimed":{}, "created":time.time()}
        GIFT_STATE["box_draft"] = None; _gift_save()
        keyboard = _gift_keyboard([[('🎁 Receive your gift box', f"box:open:{cid}")]])
        for gid in gids:
            try:
                await context.bot.send_message(int(gid), f"🎁 {html_escape(GIFT_STATE['campaigns'][cid]['title'])}\n{html_escape(GIFT_STATE['campaigns'][cid].get('caption',''))}\nA special gift is waiting for you!", reply_markup=keyboard)
            except Exception as exc: print(f"Gift box announcement failed for {gid}: {exc}")
        return await q.edit_message_text(f"Gift boxes activated in {len(gids)} group(s).")

    if data.startswith("mg:"):
        md = GIFT_STATE.get("mass_drafts", {}).get(str(user_id))
        if not md or int(md.get("owner_id",0)) != user_id: return await q.answer("No active mass-gift setup.", show_alert=True)
        if data == "mg:cancel":
            GIFT_STATE["mass_drafts"].pop(str(user_id),None); _gift_save(); return await q.edit_message_text("Mass gift cancelled.")
        if data.startswith("mg:type:"):
            kind=data.split(":",2)[2]; md["type"]=kind; md["step"]="reward_value"
            if kind == "theft": await q.edit_message_text("Enter the theft-card value: 500, 1000, 5000 or 10000.")
            elif kind == "superbomb": await q.edit_message_text("Enter the number of super bombs to give each player.")
            elif kind == "bomb": await q.edit_message_text("Enter the number of standard bombs to give each player.")
            elif kind == "roulette": await q.edit_message_text("Enter the number of free roulette credits to give each player.")
            else: await q.edit_message_text("Enter the AURA points to give each player.")
            return
        if data.startswith("mg:media:"):
            media=data.split(":",2)[2]; md["media_type"]=media
            if media == "text": md["step"]="text_content"; return await q.edit_message_text("Send the announcement text.")
            md["step"]="media_upload"; return await q.edit_message_text(f"Now send the {media}.")
        if data.startswith("mg:target:"):
            target=data.split(":",2)[2]
            gids=[gid for gid,g in AURA.get("groups",{}).items() if g.get("enabled")] if target=="all" else [target]
            md["groups"]=gids; md["step"]="confirm"
            preview=(f"MASS GIFT\nTitle: {md.get('occasion')}\nReward: {md.get('type')} x {md.get('value')}\nGroups: {len(gids)}\nCaption: {md.get('caption','')}")
            return await q.edit_message_text(preview, reply_markup=_gift_keyboard([[('Confirm and send','mg:confirm'),('Cancel','mg:cancel')]]))
        if data == "mg:confirm":
            kind=md.get("type"); value=int(md.get("value",1))
            if kind == "theft" and value not in (500,1000,5000,10000): return await q.answer("Allowed theft-card values: 500, 1000, 5000, 10000.", show_alert=True)
            cid=str(GIFT_STATE["next_id"]); GIFT_STATE["next_id"]+=1
            camp={"kind":"mass", "title":md.get("occasion","Gift"), "groups":md.get("groups",[]), "reward":{"type":kind,"value":value,"quantity":1}, "caption":md.get("caption",""), "media_type":md.get("media_type","text"), "file_id":md.get("file_id"), "applied":{}, "created":time.time()}
            GIFT_STATE["campaigns"][cid]=camp; GIFT_STATE["mass_drafts"].pop(str(user_id),None); _gift_save()
            for gid in camp["groups"]:
                group=_ag(gid)
                for uid,p in group.get("players",{}).items():
                    if p.get("joined"):
                        marker=f"{gid}:{uid}"
                        if marker not in camp["applied"]:
                            await _gift_apply_reward(context,int(gid),int(uid),camp["reward"])
                            camp["applied"][marker]=True
                            _gift_save()
                _aura_save(); _gift_save()
                try:
                    reward_kind = camp["reward"]["type"]
                    announcement_keyboard = _gift_keyboard([[('🎁 Use your gift', 'mass:use')]]) if reward_kind in ("bomb", "superbomb", "theft") else None
                    await gift_media_send(context,int(gid),camp["media_type"],camp.get("file_id"),f"🎁 {camp['title']}\n{camp.get('caption','')}", announcement_keyboard)
                except Exception as exc: print(f"Mass gift announcement failed for {gid}: {exc}")
            return await q.edit_message_text("Mass gift confirmed and distributed.")

    if data == "mass:use":
        chat_id = q.message.chat_id
        profile = _ap(chat_id, user_id)
        inv = profile.get("gift_inventory", {})
        rows = []
        for kind, label in (("bomb", "Use a standard bomb"), ("superbomb", "Use a super bomb")):
            if int(inv.get(kind, 0)) > 0:
                rows.append([(f"{label} ({int(inv[kind])})", f"use:start:{chat_id}:{kind}")])
        for value, count in inv.get("theft", {}).items():
            if int(count) > 0:
                rows.append([(f"Use theft card {int(value):,} ({int(count)})", f"use:start:{chat_id}:theft:{int(value)}")])
        if not rows:
            return await q.answer("You have no usable gift items in this group.", show_alert=True)
        rows.append([("Close", "mass:close")])
        await q.answer("Opening your gift inventory")
        return await context.bot.send_message(chat_id, "Choose which gift item to use:", reply_markup=_gift_keyboard(rows))
    if data == "mass:close":
        return await q.edit_message_text("Gift inventory menu closed.")

    if data.startswith("box:open:"):
        cid=data.split(":",2)[2]; camp=GIFT_STATE.get("campaigns",{}).get(cid)
        if not camp or camp.get("kind")!="box" or str(q.message.chat_id) not in camp.get("groups",[]): return await q.answer("This gift box is unavailable.",show_alert=True)
        if not _ap(q.message.chat_id,user_id).get("joined"): return await q.answer("Join AURA in this group first.",show_alert=True)
        marker=f"{q.message.chat_id}:{user_id}"
        if marker in camp["claimed"]: return await q.answer("You have already opened your gift box.",show_alert=True)
        prizes=[{"type":"aura","value":100},{"type":"aura","value":200},{"type":"aura","value":400},{"type":"roulette","value":1},{"type":"bomb","value":1},{"type":"bomb","value":3},{"type":"superbomb","value":1}]+[{"type":"theft","value":v} for v in (500,1000,5000,10000)]
        prize=random.choice(prizes); camp["claimed"][marker]={"prize":prize,"used":0}; _gift_save()
        await q.answer("Your gift box is open!")
        name=html_escape(q.from_user.full_name)
        if prize["type"]=="aura":
            await _aura_apply_score(context,q.message.chat_id,user_id,prize["value"],"Mystery gift box",None)
            return await context.bot.send_message(q.message.chat_id, f"🎁 {name}'s gift box opened!\n✨ You received +{prize['value']} AURA.")
        profile=_ap(q.message.chat_id,user_id); profile.setdefault("gift_inventory",{"bomb":0,"superbomb":0,"theft":{},"roulette":0})
        inv=profile["gift_inventory"]
        if prize["type"]=="roulette": inv["roulette"]+=1; _aura_save(); return await context.bot.send_message(q.message.chat_id, f"🎁 {name}'s gift box opened!\n🎡 You received 1 free roulette credit.")
        if prize["type"] in ("bomb","superbomb"):
            inv[prize["type"]]+=prize["value"]; _aura_save()
            return await context.bot.send_message(q.message.chat_id, f"🎁 {name}'s gift box opened!\n💣 You received {prize['value']} {'super bomb(s)' if prize['type']=='superbomb' else 'bomb(s)' }.",reply_markup=_gift_keyboard([[('Continue: choose players',f"use:start:{q.message.chat_id}:{prize['type']}")]]))
        value=prize["value"]; inv.setdefault("theft",{})[str(value)]=inv["theft"].get(str(value),0)+1; _aura_save()
        return await context.bot.send_message(q.message.chat_id, f"🎁 {name}'s gift box opened!\n🃏 You received a {value:,} AURA theft card.",reply_markup=_gift_keyboard([[('Continue: choose a player',f"use:start:{q.message.chat_id}:theft:{value}")]]))

    if data.startswith("use:start:"):
        parts=data.split(":"); gid=int(parts[2]); kind=parts[3]; value=int(parts[4]) if len(parts)>4 else 0
        if gid!=q.message.chat_id: return await q.answer("Wrong group.",show_alert=True)
        profile=_ap(gid,user_id); inv=profile.get("gift_inventory",{})
        if kind=="theft": available=int(inv.get("theft",{}).get(str(value),0)); eligible=[(uid,p) for uid,p in _ag(gid)["players"].items() if p.get("joined") and uid!=str(user_id) and int(p.get("score",0))>=value]
        else: available=int(inv.get(kind,0)); eligible=[(uid,p) for uid,p in _ag(gid)["players"].items() if p.get("joined") and uid!=str(user_id)]
        if not available: return await q.answer("You do not have this item anymore.",show_alert=True)
        if not eligible:
            if kind == "theft":
                inv.setdefault("theft", {})[str(value)] = max(0, available - 1); _aura_save()
                return await q.edit_message_text(f"🃏 No eligible player has {value:,} AURA. Your theft card has been consumed.")
            return await q.answer("No eligible players are available in this group.",show_alert=True)
        campid=str(GIFT_STATE.get("next_id", 1)); GIFT_STATE["next_id"] = int(campid) + 1
        GIFT_STATE.setdefault("uses",{})[campid]={"chat_id":gid,"user_id":user_id,"kind":kind,"value":value,"remaining":3 if kind=="bomb" and available>=3 else 1,"selected":[]}
        _gift_save(); rows=[]
        for uid,p in eligible[:70]:
            try: m=await context.bot.get_chat_member(gid,int(uid)); label=m.user.full_name
            except Exception: label=f"Player {uid}"
            rows.append([(label[:55],f"use:target:{campid}:{uid}")])
        rows.append([("Cancel",f"use:cancel:{campid}")])
        await q.answer("Choose your target")
        return await context.bot.send_message(gid, "Choose a different player for each item:",reply_markup=_gift_keyboard(rows))

    if data.startswith("use:cancel:"):
        GIFT_STATE.get("uses",{}).pop(data.split(":",2)[2],None); _gift_save(); return await q.edit_message_text("Selection cancelled. Your item remains in inventory.")
    if data.startswith("use:target:"):
        _,_,use_id,target_s=data.split(":",3); use=GIFT_STATE.get("uses",{}).get(use_id)
        if not use or int(use["user_id"])!=user_id: return await q.answer("This selection has expired.",show_alert=True)
        gid=int(use["chat_id"]); target=int(target_s); kind=use["kind"]; value=int(use["value"])
        if target==user_id or str(target) not in _ag(gid).get("players",{}): return await q.answer("Invalid target.",show_alert=True)
        profile=_ap(gid,user_id); inv=profile.setdefault("gift_inventory",{"bomb":0,"superbomb":0,"theft":{},"roulette":0})
        if kind=="theft":
            target_profile = _ap(gid,target)
            if int(inv.get("theft",{}).get(str(value),0))<1 or int(target_profile.get("score",0))<value: return await q.answer("Target no longer has enough AURA.",show_alert=True)
            if _aura_active(target_profile) or _aura_active(profile): return await q.answer("This player cannot participate in score transfers right now.",show_alert=True)
            inv["theft"][str(value)]-=1
            await _aura_apply_score(context,gid,target,-value,"Gift theft card",user_id); await _aura_apply_score(context,gid,user_id,value,"Gift theft card",target)
            await q.answer("Theft card used!")
            try:
                thief_member = await context.bot.get_chat_member(gid, user_id)
                thief_name = thief_member.user.full_name
            except Exception:
                thief_name = q.from_user.full_name
            try:
                victim_member = await context.bot.get_chat_member(gid, target)
                victim_name = victim_member.user.full_name
            except Exception:
                victim_name = str(target_profile.get("name") or "Player")
            thief_link = f'<a href="tg://user?id={user_id}">{html_escape(thief_name)}</a>'
            victim_link = f'<a href="tg://user?id={target}">{html_escape(victim_name)}</a>'
            return await q.edit_message_text(
                f"🃏 {thief_link} stole {value:,} AURA from {victim_link}.",
                parse_mode="HTML", disable_web_page_preview=True
            )
        if str(target) in use["selected"]: return await q.answer("Choose a different player.",show_alert=True)
        if int(inv.get(kind,0))<1: return await q.answer("No items remaining.",show_alert=True)
        amount=random.randint(800,10000) if kind=="superbomb" else random.randint(200,800)
        inv[kind]-=1; use["selected"].append(str(target)); use["remaining"]-=1
        await _aura_apply_score(context,gid,target,-amount,"Gift box bomb",user_id); _aura_save(); _gift_save()
        try: target_member=await context.bot.get_chat_member(gid,target); target_name=html_escape(target_member.user.full_name)
        except Exception: target_name=f"Player {target}"
        if use["remaining"]>0:
            rows=[]
            for uid,p in _ag(gid)["players"].items():
                if p.get("joined") and uid!=str(user_id) and uid not in use["selected"]:
                    try: m=await context.bot.get_chat_member(gid,int(uid)); label=m.user.full_name
                    except Exception: label=f"Player {uid}"
                    rows.append([(label[:55],f"use:target:{use_id}:{uid}")])
            rows.append([("Finish",f"use:cancel:{use_id}")])
            return await q.edit_message_text(f"💣 {target_name} lost {amount:,} AURA.\nChoose target {len(use['selected'])+1} of 3.",reply_markup=_gift_keyboard(rows))
        GIFT_STATE.get("uses",{}).pop(use_id,None); _gift_save()
        return await q.edit_message_text(f"💣 {target_name} lost {amount:,} AURA.\nAll selected gift bombs have been used.")
    await q.answer()

# ======================= END OWNER CONTROLS & GIFT SYSTEMS =======================

def register_aura_handlers(app):
    # AURA commands are group-only and have one canonical spelling each.
    app.add_handler(CommandHandler("manual_aura_on", manual_aura_on), group=-1)
    app.add_handler(CommandHandler("manual_aura_off", manual_aura_off), group=-1)
    app.add_handler(CommandHandler("mass_gift", mass_gift_start), group=-1)
    app.add_handler(MessageHandler(filters.TEXT & filters.Regex(r"^ارسال جعبه کادو به بازیکنان$"), giftbox_start_phrase), group=-1)
    app.add_handler(MessageHandler(filters.ALL, gift_owner_message), group=1)
    app.add_handler(CallbackQueryHandler(gift_callback, pattern=r"^(gb:|mg:|box:|use:|mass:)"), group=-1)
    app.add_handler(CommandHandler("aura_start", aura_start), group=-1)
    app.add_handler(CommandHandler("aura_stop", aura_stop), group=-1)
    app.add_handler(CommandHandler("guide", aura_help), group=-1)
    app.add_handler(CommandHandler("join", aura_join), group=-1)
    app.add_handler(CommandHandler("aura", aura_score_cmd), group=-1)
    app.add_handler(CommandHandler("profile", aura_profile), group=-1)
    app.add_handler(CommandHandler("top", aura_top), group=-1)
    app.add_handler(CommandHandler("quiz", aura_quiz), group=-1)
    app.add_handler(CommandHandler("fight", aura_fight), group=-1)
    app.add_handler(CommandHandler("bet", aura_bet), group=-1)
    app.add_handler(CommandHandler("history", aura_history), group=-1)
    app.add_handler(CommandHandler("farm", aura_farm), group=-1)
    app.add_handler(CommandHandler("bomb", aura_bomb), group=-1)
    app.add_handler(CallbackQueryHandler(aura_quiz_callback, pattern=r"^aquiz:"), group=-1)
    app.add_handler(CallbackQueryHandler(aura_fight_callback, pattern=r"^afight:"), group=-1)
    app.add_handler(MessageHandler(
        filters.TEXT & filters.Regex(r"^ثبت خایمالی$") & filters.REPLY,
        aura_cheat_report
    ), group=-1)
    app.add_handler(MessageHandler(
        filters.StatusUpdate.NEW_CHAT_MEMBERS, aura_invite_reward
    ), group=-1)
    app.add_handler(ChatMemberHandler(
        aura_invite_departure, ChatMemberHandler.CHAT_MEMBER
    ), group=-1)
    app.add_handler(MessageHandler(
        filters.TEXT & filters.Regex(r"(?i)^[+-]Aura\d+$") & filters.REPLY,
        aura_owner_score
    ), group=-1)
    app.add_handler(MessageHandler(
        filters.TEXT & filters.REPLY, aura_score_phrase
    ), group=-1)
    app.add_handler(CommandHandler("roulette_setup", roulette_setup), group=-1)
    app.add_handler(CommandHandler("roulette_edit", roulette_edit), group=-1)
    app.add_handler(CommandHandler("roulette", aura_roulette), group=-1)
    app.add_handler(CallbackQueryHandler(weekly_bomb_callback, pattern=r"^wbomb:"), group=-1)
    app.add_handler(CallbackQueryHandler(roulette_setup_callback, pattern=r"^roulette_setup:"), group=-1)
    app.add_handler(CallbackQueryHandler(roulette_edit_callback, pattern=r"^roulette_edit:"), group=-1)
    app.add_handler(MessageHandler(filters.ANIMATION, roulette_setup_animation), group=-1)
    app.add_handler(CommandHandler("teamfight_setup", teamfight_setup), group=-1)
    app.add_handler(CommandHandler("teamupfight", teamfight_start), group=-1)
    app.add_handler(CommandHandler("negativefight", negative_fight_start), group=-1)
    app.add_handler(CallbackQueryHandler(negative_fight_callback, pattern=r"^(nf:|nfmove:)"), group=-1)
    app.add_handler(CallbackQueryHandler(teamfight_setup_callback, pattern=r"^tfsetup:"), group=-1)
    app.add_handler(CallbackQueryHandler(teamfight_callback, pattern=r"^(tf:|tfmove:)"), group=-1)

# ===================== END AURA GAME ADD-ON =====================


# ===================== MEMBER VERIFICATION =====================
from telegram.ext import ApplicationHandlerStop
from telegram import InlineKeyboardMarkup, InlineKeyboardButton
from html import escape as _verify_escape

VERIFY_FILE = persistent_file('member_verification.json')
VERIFY = _load_json_dict(VERIFY_FILE, {})

def _vgroup(cid):
    return VERIFY.setdefault(str(cid), {'enabled': False, 'pending': {}, 'special': []})

def _vsave():
    _save_json(VERIFY_FILE, VERIFY)

def _vname(user):
    name = _verify_escape(user.full_name)
    return f'<a href="tg://user?id={user.id}">{name}</a>'

async def _vauthorized(context, cid, uid):
    g = _vgroup(cid)
    if str(uid) in g.get('special', []):
        return True
    try:
        m = await context.bot.get_chat_member(cid, uid)
        return m.status in ('creator', 'administrator')
    except Exception:
        return False

async def _vjoin(update, context):
    e = update.chat_member
    if not e or e.chat.type not in ('group', 'supergroup'): return
    g = _vgroup(e.chat.id)
    if not g.get('enabled'): return
    def inside(m):
        return m.status in ('member','administrator','creator') or (m.status == 'restricted' and m.is_member)
    if inside(e.old_chat_member) or not inside(e.new_chat_member): return
    u = e.new_chat_member.user
    if u.is_bot: return
    # Only joins observed after enabling are pending; never scan existing members.
    g.setdefault('pending', {})[str(u.id)] = {'notice': None}
    _vsave()

async def _vguard(update, context):
    msg, chat, user = update.effective_message, update.effective_chat, update.effective_user
    if not msg or not chat or chat.type not in ('group','supergroup') or not user or user.is_bot: return
    g = _vgroup(chat.id)
    p = g.get('pending', {}).get(str(user.id))
    if not g.get('enabled') or p is None: return
    # Service join messages are not messages from the joining member.
    if msg.new_chat_members or msg.left_chat_member: return
    try:
        await msg.delete()
    except Exception as exc:
        print('Verification delete failed:', exc)
        raise ApplicationHandlerStop
    if not p.get('notice'):
        try:
            kb = InlineKeyboardMarkup([[InlineKeyboardButton('✅ Verify Identity', callback_data=f'verify:{user.id}:yes'), InlineKeyboardButton('⏳ Not Now', callback_data=f'verify:{user.id}:no')]])
            notice = await context.bot.send_message(chat.id, f'🔐 {_vname(user)} wants to send messages in this group.\nDo you confirm their identity?', parse_mode='HTML', reply_markup=kb)
            p['notice'] = notice.message_id
            _vsave()
        except Exception as exc:
            print('Verification notice failed:', exc)
    raise ApplicationHandlerStop

async def _vcontrol(update, context):
    msg, chat, user = update.effective_message, update.effective_chat, update.effective_user
    if not msg or not chat or chat.type not in ('group','supergroup') or not user: return
    if not await _vauthorized(context, chat.id, user.id): return
    g = _vgroup(chat.id)
    text = (msg.text or '').strip()
    cmd = text.split()[0].split('@')[0].lower() if text else ''
    if cmd == '/verification':
        # Only administrators can change the mode.
        try:
            m = await context.bot.get_chat_member(chat.id, user.id)
            if m.status not in ('creator','administrator'): return
        except Exception: return
        arg = text.split()[1].lower() if len(text.split()) > 1 else 'status'
        if arg in ('on','off'):
            g['enabled'] = arg == 'on'; _vsave()
        await msg.reply_text('Member verification: ' + ('ON' if g['enabled'] else 'OFF'), reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton('🟢 Enable', callback_data='vconfig:on'), InlineKeyboardButton('🔴 Disable', callback_data='vconfig:off')]]))
        return
    if _norm(text) == _norm('عضو ویژه وات') and msg.reply_to_message and msg.reply_to_message.from_user:
        try:
            m = await context.bot.get_chat_member(chat.id, user.id)
            if m.status not in ('creator','administrator'): return
        except Exception: return
        target = msg.reply_to_message.from_user
        if target.is_bot: return
        if str(target.id) not in g['special']: g['special'].append(str(target.id))
        _vsave(); await msg.reply_text('Special verifier added.'); return
    if ('تایید هویت' in _norm(text).replace('ئ','ی') or 'verify identity' in _norm(text).lower()) and msg.reply_to_message and msg.reply_to_message.from_user:
        target = msg.reply_to_message.from_user
    elif ('تایید هویت' in _norm(text).replace('ئ','ی') or 'verify identity' in _norm(text).lower()) and msg.entities:
        target = next((e.user for e in msg.entities if e.type == 'text_mention' and e.user), None)
        if not target:
            match = re.search(r'@([A-Za-z0-9_]+)', text)
            if match:
                for uid in g['pending']:
                    try:
                        m = await context.bot.get_chat_member(chat.id, int(uid))
                        if (m.user.username or '').lower() == match.group(1).lower(): target = m.user; break
                    except Exception: pass
    else: return
    if target and str(target.id) in g['pending']:
        g['pending'].pop(str(target.id), None); _vsave()
        await msg.reply_text('Identity verified.');

async def _vconfig(update, context):
    q = update.callback_query
    if not q or not q.message: return
    cid = q.message.chat.id
    try:
        m = await context.bot.get_chat_member(cid, q.from_user.id)
        if m.status not in ('creator', 'administrator'):
            await q.answer('Admins only.', show_alert=True); return
    except Exception:
        await q.answer('Cannot verify permissions.', show_alert=True); return
    g = _vgroup(cid); g['enabled'] = q.data == 'vconfig:on'; _vsave()
    await q.answer('Saved.')
    await q.edit_message_text('Member verification: ' + ('ON' if g['enabled'] else 'OFF'), reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton('🟢 Enable', callback_data='vconfig:on'), InlineKeyboardButton('🔴 Disable', callback_data='vconfig:off')]]))

async def _vbutton(update, context):
    q = update.callback_query
    if not q or not q.message: return
    cid = q.message.chat.id
    if not await _vauthorized(context, cid, q.from_user.id):
        await q.answer('Not authorized.', show_alert=True); return
    _, uid, action = q.data.split(':')
    g = _vgroup(cid); p = g.get('pending', {}).get(uid)
    if not p:
        await q.answer('Request already closed.'); return
    if action == 'yes':
        g['pending'].pop(uid, None); _vsave()
        await q.answer('Verified.'); await q.edit_message_text('✅ Identity verified.')
    else:
        p['notice'] = 'deferred'; _vsave()
        await q.answer('Not verified.'); await q.edit_message_text('⏳ Verification deferred.')


# ===================== PENALTY SHOOTOUT =====================
PEN_FILE = persistent_file('penalty_shootout.json')
PEN = _load_json_dict(PEN_FILE, {})
PEN.setdefault('groups', {})
PEN.setdefault('animations', {})
PEN.setdefault('draft', None)
PEN_DIR = ('left', 'center', 'right')

def _psave(): _save_json(PEN_FILE, PEN)
def _pg(cid): return PEN['groups'].setdefault(str(cid), {'lobby': None, 'losses': {}})
def _pkey(color, shot, keeper): return f'{color}:{shot}:{keeper}'

async def penalty_setup(update, context):
    if not update.effective_chat or update.effective_chat.type != 'private' or not await _aura_owner(update): return
    PEN['draft'] = {'step': 0, 'animations': {}}; _psave()
    await update.effective_message.reply_text('Penalty GIF setup: send GIF 1/18. Blue shooter, shot LEFT, keeper LEFT. Send one GIF at a time. /penalty_setup restarts.')

def _pstep(i):
    color = 'blue' if i < 9 else 'red'
    return color, PEN_DIR[(i % 9)//3], PEN_DIR[i % 3]

async def penalty_media(update, context):
    if not update.effective_chat or update.effective_chat.type != 'private' or not await _aura_owner(update): return
    d = PEN.get('draft'); msg = update.effective_message
    if not d or d['step'] >= 18 or not msg: return
    media = msg.animation or msg.video
    if not media: return
    i = d['step']; color, shot, keeper = _pstep(i)
    d['animations'][_pkey(color, shot, keeper)] = media.file_id
    d['step'] += 1; _psave()
    if d['step'] < 18:
        c,s,k = _pstep(d['step'])
        await msg.reply_text(f'Next GIF {d["step"]+1}/18: {c.upper()} shooter, shot {s.upper()}, keeper {k.upper()}.')
    else:
        for key, fid in d['animations'].items():
            try: await context.bot.send_animation(update.effective_chat.id, fid, caption=key)
            except Exception as exc: print('Penalty preview:', exc)
        await msg.reply_text('Save these 18 GIFs?', reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton('Save',callback_data='pset:yes'), InlineKeyboardButton('Cancel',callback_data='pset:no')]]))

async def penalty_setup_cb(update, context):
    q=update.callback_query
    if not await _aura_owner(update): return await q.answer('Owner only.', show_alert=True)
    d=PEN.get('draft')
    if not d: return await q.answer('No setup active.')
    if q.data=='pset:yes' and len(d['animations'])==18: PEN['animations']=dict(d['animations'])
    PEN['draft']=None; _psave(); await q.answer('Saved.' if q.data=='pset:yes' else 'Cancelled.'); await q.edit_message_text('Penalty setup finished.')

async def penalty_start(update, context):
    chat,user,msg=update.effective_chat,update.effective_user,update.effective_message
    if not chat or chat.type not in ('group','supergroup') or not user: return
    if not _ag(chat.id).get('enabled') or not _ap(chat.id,user.id).get('joined'): return await msg.reply_text('Join AURA first with /join.')
    if len(PEN['animations'])!=18: return await msg.reply_text('Owner must configure /penalty_setup in private chat first.')
    g=_pg(chat.id); tf=_tf_group(chat.id)
    if g['lobby'] or tf.get('lobby') or tf.get('negative_lobby') or tf.get('negative_match'): return await msg.reply_text('Another fight or lobby is active.')
    losses=g['losses'].get(str(user.id),[])
    if len([t for t in losses if time.time()-t<86400])>=8: return await msg.reply_text('Penalty cooldown active.')
    l={'creator':user.id,'players':[{'id':user.id,'name':user.full_name}], 'created':time.time(),'status':'joining','message':None,'id':str(int(time.time()*1000))}
    g['lobby']=l; _psave()
    m=await msg.reply_text('⚽ PENALTY SHOOTOUT — waiting for an opponent. Lobby closes in 3 minutes.', reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton('Accept',callback_data='pen:join:'+l['id'])],[InlineKeyboardButton('❌ Close lobby',callback_data='pen:close:'+l['id'])]]))
    l['message']=m.message_id; _psave()

def _pturn(l):
    n=len(l['kicks']); return n%2, 1-n%2

def _pdone(l):
    goals=l['goals']; taken=l['taken']
    if max(taken)<=5:
        for i in (0,1):
            if goals[i]>goals[1-i]+max(0,5-taken[1-i]): return i
    if min(taken)>=5 and taken[0]==taken[1] and goals[0]!=goals[1]: return 0 if goals[0]>goals[1] else 1
    return None

async def _pnext(context,cid,l):
    shooter,keeper=_pturn(l); l['choices']={}; l['resolving']=False; l['deadline']=time.time()+20; _psave()
    buttons=lambda role: [[InlineKeyboardButton(d.upper(),callback_data=f'pen:{role}:{l["id"]}:{d}') for d in PEN_DIR]]
    await context.bot.send_message(cid,f'⚽ Kick {len(l["kicks"])+1} | Blue {l["goals"][0]} – {l["goals"][1]} Red\n{l["players"][shooter]["name"]}: shoot\n{l["players"][keeper]["name"]}: save\n20 seconds.',reply_markup=InlineKeyboardMarkup(buttons('shot')+buttons('keep')))

async def _pfinishkick(context,cid,l):
    if l.get('status')!='match' or l.get('resolving'): return
    l['resolving']=True
    s,k=_pturn(l); choices=l['choices']; shot=choices.get('shot'); keep=choices.get('keep')
    goal=bool(shot and (not keep or shot!=keep)); l['goals'][s]+=int(goal); l['taken'][s]+=1; l['kicks'].append([shot,keep,goal]); l['deadline']=time.time()+3600
    winner=_pdone(l); _psave()
    if shot and keep:
        fid=PEN['animations'].get(_pkey(('blue','red')[s],shot,keep))
        if fid:
            try: await context.bot.send_animation(cid,fid,caption='⚽ Goal!' if goal else '🧤 Saved!')
            except Exception as exc: print('Penalty GIF:',exc)
    else: await context.bot.send_message(cid,'⚽ Goal (keeper timeout).' if goal else '❌ Miss (shooter timeout).')
    if winner is not None:
        g=_pg(cid); win=l['players'][winner]; lose=l['players'][1-winner]; now=time.time()
        for player,amount in ((win,100),(lose,-250)):
            await _aura_apply_score(context,cid,player['id'],amount,'Penalty shootout')
        wp=_ap(cid,win['id']); wp['penalty_wins']=int(wp.get('penalty_wins',0))+1
        g['losses'][str(lose['id'])]=[t for t in g['losses'].get(str(lose['id']),[]) if now-t<86400]+[now]
        g['lobby']=None; _psave(); _aura_save()
        await context.bot.send_message(cid,f'🏆 {win["name"]} wins {l["goals"][0]}–{l["goals"][1]}! +100 AURA. {lose["name"]}: -250 AURA.')
    else: await _pnext(context,cid,l)

async def penalty_cb(update,context):
    q=update.callback_query; chat=update.effective_chat; u=q.from_user; parts=q.data.split(':')
    if not chat or chat.type not in ('group','supergroup') or len(parts)<3: return await q.answer('Group only.')
    g=_pg(chat.id); l=g.get('lobby')
    if not l or l['id']!=parts[2]: return await q.answer('Lobby expired.',show_alert=True)
    action=parts[1]
    if action=='close':
        if l['status']!='joining' or u.id!=l['creator']: return await q.answer('Creator only.',show_alert=True)
        g['lobby']=None; _psave(); await q.answer('Closed.');
        try: await q.delete_message()
        except Exception: pass
    elif action=='join':
        if l['status']!='joining' or u.id==l['creator']: return await q.answer('Cannot join.',show_alert=True)
        if not _ap(chat.id,u.id).get('joined'): return await q.answer('Join AURA first.',show_alert=True)
        if len([t for t in g['losses'].get(str(u.id),[]) if time.time()-t<86400])>=8: return await q.answer('Penalty cooldown active.',show_alert=True)
        l['players'].append({'id':u.id,'name':u.full_name}); l.update(status='match', kicks=[], goals=[0,0], taken=[0,0], choices={}, resolving=False, deadline=time.time()+20); _psave(); await q.answer('Accepted.')
        try: await q.delete_message()
        except Exception: pass
        await _pnext(context,chat.id,l)
    elif action in ('shot','keep') and len(parts)==4:
        if l['status']!='match' or time.time()>=l['deadline'] or parts[3] not in PEN_DIR: return await q.answer('Time is up.',show_alert=True)
        s,k=_pturn(l); expected=l['players'][s if action=='shot' else k]['id']
        if u.id!=expected or action in l['choices']: return await q.answer('Not your choice or already locked.',show_alert=True)
        l['choices'][action]=parts[3]; _psave(); await q.answer('Choice locked.')
        if len(l['choices'])==2: await _pfinishkick(context,chat.id,l)

async def penalty_tick(context):
    for cid,g in list(PEN['groups'].items()):
        l=g.get('lobby')
        if not l: continue
        if l['status']=='joining' and time.time()-l['created']>=180:
            g['lobby']=None; _psave()
            if l.get('message'):
                try: await context.bot.delete_message(int(cid),l['message'])
                except Exception: pass
        elif l['status']=='match' and 'kicks' not in l:
            # Recover a lobby stuck at acceptance by the previous version.
            l.update(kicks=[], goals=[0,0], taken=[0,0], choices={}, resolving=False)
            await _pnext(context,int(cid),l)
        elif l['status']=='match' and time.time()>=l.get('deadline',0):
            await _pfinishkick(context,int(cid),l)


def main():

    app = (
    Application.builder()
    .token(TOKEN)
    .connect_timeout(30)
    .read_timeout(30)
    .write_timeout(30)
    .pool_timeout(30)
    .post_init(aura_publish_commands)
    .build()
)

    app.add_handler(CallbackQueryHandler(_vconfig, pattern=r"^vconfig:(on|off)$"), group=-101)
    app.add_handler(ChatMemberHandler(_vjoin, ChatMemberHandler.CHAT_MEMBER), group=-101)
    app.add_handler(CallbackQueryHandler(_vbutton, pattern=r"^verify:[0-9]+:(yes|no)$"), group=-101)
    app.add_handler(MessageHandler(filters.ALL, _vguard), group=-100)
    app.add_handler(MessageHandler(filters.TEXT, _vcontrol), group=-99)
    app.add_handler(CommandHandler('penalty_setup', penalty_setup), group=-1)
    app.add_handler(CommandHandler('penalty', penalty_start), group=-1)
    app.add_handler(CallbackQueryHandler(penalty_setup_cb, pattern=r'^pset:(yes|no)$'), group=-1)
    app.add_handler(CallbackQueryHandler(penalty_cb, pattern=r'^pen:'), group=-1)
    app.add_handler(MessageHandler(filters.ChatType.PRIVATE & (filters.ANIMATION | filters.VIDEO), penalty_media), group=-1)
    register_aura_handlers(app)

    app.add_handler(
        MessageHandler(
            filters.StatusUpdate.NEW_CHAT_MEMBERS,
            welcome_new_member
        )
    )

    app.add_handler(
        MessageHandler(
            filters.ALL,
            reply
        )
    )
    app.job_queue.run_repeating(
        scheduled_actions_tick,
        interval=30,
        first=30,
        job_kwargs={"misfire_grace_time": None}
    )
    app.job_queue.run_repeating(teamfight_timeout_tick, interval=1, first=1, job_kwargs={"misfire_grace_time": None})
    app.job_queue.run_repeating(penalty_tick, interval=1, first=1)
    print("Bot started...")
    app.run_polling(drop_pending_updates=True, allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
