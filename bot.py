"""
Telegram Video Bot — Production Ready
Single fixed admin system.
"""

import os
import json
import time
import threading
import logging

import telebot
from telebot import types

# ─────────────────────────────────────────────
# LOGGING
# ─────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.StreamHandler(),
        logging.FileHandler("bot.log", encoding="utf-8"),
    ],
)
logger = logging.getLogger(__name__)

# ─────────────────────────────────────────────
# CONFIG
# ─────────────────────────────────────────────
BOT_TOKEN = "8688687343:AAEyV8zoxgmiRwxIrVue4XE3_7VY1KLuMSY"
ADMIN_ID  = 713914937   # only this user has admin access — never changes

DATA_DIR    = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")
VIDEOS_FILE = os.path.join(DATA_DIR, "videos.json")
USERS_FILE  = os.path.join(DATA_DIR, "users.json")
CONFIG_FILE = os.path.join(DATA_DIR, "config.json")

os.makedirs(DATA_DIR, exist_ok=True)

# ─────────────────────────────────────────────
# JSON STORAGE
# ─────────────────────────────────────────────

_file_lock = threading.Lock()

def _load_json(path, default):
    try:
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
    except (json.JSONDecodeError, OSError) as e:
        logger.warning("Corrupt JSON at %s (%s). Resetting.", path, e)
    return default() if callable(default) else default


def _save_json(path, data):
    with _file_lock:
        tmp = path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            os.replace(tmp, path)
        except OSError as e:
            logger.error("Failed to save %s: %s", path, e)


def _default_videos():
    return {"next_id": 1, "videos": []}

def _default_users():
    return {}

def _default_config():
    return {
        "maintenance_mode": False,
        "force_subscribe": False,
        "channels": [],
        "auto_delete_timer": 0,
    }


def load_videos():
    d = _load_json(VIDEOS_FILE, _default_videos)
    if not isinstance(d, dict) or "videos" not in d:
        d = _default_videos()
    if "next_id" not in d:
        d["next_id"] = max((v["id"] for v in d["videos"]), default=0) + 1
    return d

def save_videos(data):
    _save_json(VIDEOS_FILE, data)

def load_users():
    d = _load_json(USERS_FILE, _default_users)
    return d if isinstance(d, dict) else {}

def save_users(data):
    _save_json(USERS_FILE, data)

def load_config():
    d = _load_json(CONFIG_FILE, _default_config)
    if not isinstance(d, dict):
        d = _default_config()
    for k, v in _default_config().items():
        d.setdefault(k, v)
    return d

def save_config(data):
    _save_json(CONFIG_FILE, data)


def init_storage():
    if not os.path.exists(VIDEOS_FILE):
        save_videos(_default_videos())
    if not os.path.exists(USERS_FILE):
        save_users(_default_users())
    if not os.path.exists(CONFIG_FILE):
        save_config(_default_config())
    logger.info("Storage initialised.")


# ─────────────────────────────────────────────
# USER HELPERS
# ─────────────────────────────────────────────

def is_admin(uid):
    """Only the single fixed ADMIN_ID has admin rights."""
    return uid == ADMIN_ID


def get_user(uid):
    users = load_users()
    key = str(uid)
    if key not in users:
        users[key] = {
            "user_id": uid,
            "username": "",
            "first_name": "",
            "agreed": False,
            "banned": False,
            "ban_reason": "",
            "video_index": 0,
            "joined_at": int(time.time()),
            "last_active": int(time.time()),
        }
        save_users(users)
    return users[key]


def update_user(uid, **kwargs):
    users = load_users()
    key = str(uid)
    if key not in users:
        get_user(uid)
        users = load_users()
    users[key].update(kwargs)
    users[key]["last_active"] = int(time.time())
    save_users(users)


def is_banned(uid):
    if is_admin(uid):
        return False
    users = load_users()
    return users.get(str(uid), {}).get("banned", False)


# ─────────────────────────────────────────────
# BOT INSTANCE + STATE
# ─────────────────────────────────────────────

bot = telebot.TeleBot(BOT_TOKEN, parse_mode="HTML")

user_state = {}

STATE_NONE        = "none"
STATE_UPLOAD      = "uploading"
STATE_DELETE      = "deleting"
STATE_BAN         = "banning"
STATE_UNBAN       = "unbanning"
STATE_TIMER       = "setting_timer"
STATE_ADD_CHANNEL = "adding_channel"
STATE_REMOVE_CH   = "removing_channel"


def set_state(uid, state):
    user_state[uid] = state

def get_state(uid):
    return user_state.get(uid, STATE_NONE)

def clear_state(uid):
    user_state.pop(uid, None)


# ─────────────────────────────────────────────
# KEYBOARDS
# ─────────────────────────────────────────────

def user_keyboard(uid):
    """Normal user keyboard. Admin panel button shown ONLY to ADMIN_ID."""
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    kb.add(
        types.KeyboardButton("🎬 Get Video"),
        types.KeyboardButton("⏮ Previous"),
    )
    kb.add(
        types.KeyboardButton("📊 Total Videos"),
        types.KeyboardButton("ℹ️ Info"),
    )
    if is_admin(uid):
        kb.add(types.KeyboardButton("⚙️ Admin Panel"))
    return kb


def admin_keyboard():
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    kb.add(
        types.KeyboardButton("➕ Add Video"),
        types.KeyboardButton("🗑 Delete Video"),
    )
    kb.add(
        types.KeyboardButton("👥 User Stats"),
        types.KeyboardButton("🚫 Ban User"),
    )
    kb.add(
        types.KeyboardButton("✅ Unban User"),
        types.KeyboardButton("⏱ Auto Delete Timer"),
    )
    kb.add(
        types.KeyboardButton("📢 Force Subscribe"),
        types.KeyboardButton("🛠 Maintenance Mode"),
    )
    kb.add(types.KeyboardButton("🔙 Back"))
    return kb


def cancel_keyboard():
    kb = types.ReplyKeyboardMarkup(resize_keyboard=True)
    kb.add(types.KeyboardButton("❌ Cancel"))
    return kb


def agree_keyboard():
    kb = types.InlineKeyboardMarkup()
    kb.add(types.InlineKeyboardButton("✅ I Agree", callback_data="agree"))
    return kb


def verify_keyboard(channels):
    kb = types.InlineKeyboardMarkup()
    for ch in channels:
        name = ch.get("name", ch.get("username", "Channel"))
        link = ch.get("invite_link") or "https://t.me/{}".format(ch.get("username", "").lstrip("@"))
        kb.add(types.InlineKeyboardButton("📢 Join {}".format(name), url=link))
    kb.add(types.InlineKeyboardButton("✅ Verify", callback_data="verify_sub"))
    return kb


def force_sub_menu_keyboard():
    kb = types.InlineKeyboardMarkup(row_width=2)
    config = load_config()
    status = "✅ Enabled" if config["force_subscribe"] else "❌ Disabled"
    kb.add(types.InlineKeyboardButton("Status: {}".format(status), callback_data="fs_toggle"))
    kb.add(
        types.InlineKeyboardButton("➕ Add Channel", callback_data="fs_add"),
        types.InlineKeyboardButton("🗑 Remove Channel", callback_data="fs_remove"),
    )
    kb.add(types.InlineKeyboardButton("📋 List Channels", callback_data="fs_list"))
    return kb


def maintenance_menu_keyboard():
    config = load_config()
    kb = types.InlineKeyboardMarkup(row_width=2)
    status = "✅ Enabled" if config["maintenance_mode"] else "❌ Disabled"
    kb.add(types.InlineKeyboardButton("Maintenance: {}".format(status), callback_data="maint_info"))
    kb.add(
        types.InlineKeyboardButton("✅ Enable", callback_data="maint_on"),
        types.InlineKeyboardButton("❌ Disable", callback_data="maint_off"),
    )
    return kb


# ─────────────────────────────────────────────
# FORCE SUBSCRIBE
# ─────────────────────────────────────────────

def check_user_subscriptions(uid):
    config = load_config()
    if not config["force_subscribe"] or not config["channels"]:
        return []
    not_joined = []
    for ch in config["channels"]:
        try:
            member = bot.get_chat_member(ch["chat_id"], uid)
            if member.status in ("left", "kicked", "restricted"):
                not_joined.append(ch)
        except Exception as e:
            logger.warning("Could not check channel %s for user %s: %s", ch.get("chat_id"), uid, e)
            not_joined.append(ch)
    return not_joined


# ─────────────────────────────────────────────
# TEXTS
# ─────────────────────────────────────────────

DISCLAIMER_TEXT = (
    "<b>⚠️ Disclaimer</b>\n\n"
    "This bot is intended strictly for <b>educational purposes only</b>.\n\n"
    "This bot is only for users aged <b>18+</b>.\n\n"
    "By continuing, you agree to:\n"
    "• Follow Telegram Terms of Service\n"
    "• Use the bot responsibly\n"
    "• Avoid any illegal activity\n"
    "• Respect all content policies\n\n"
    "Press <b>✅ I Agree</b> to proceed."
)

INFO_TEXT = (
    "<b>ℹ️ About This Bot</b>\n\n"
    "This bot is operated for <b>educational purposes only</b>.\n\n"
    "<b>Requirements:</b>\n"
    "• You must be 18 years of age or older to use this bot.\n"
    "• You must comply with Telegram's Terms of Service.\n"
    "• You must use this bot responsibly and lawfully.\n"
    "• Any illegal activity is strictly prohibited.\n"
    "• You must respect all applicable content policies.\n\n"
    "<b>By using this bot, you acknowledge and accept these terms.</b>"
)

MAINTENANCE_TEXT = (
    "🛠 <b>Bot Maintenance</b>\n\n"
    "The bot is currently undergoing maintenance.\n"
    "Please try again later."
)


# ─────────────────────────────────────────────
# VIDEO HELPERS
# ─────────────────────────────────────────────

def get_video_by_index(index):
    data = load_videos()
    videos = data.get("videos", [])
    if not videos or index < 0 or index >= len(videos):
        return None
    return videos[index]


def get_video_count():
    return len(load_videos().get("videos", []))


def add_video(file_id):
    data = load_videos()
    vid_id = data["next_id"]
    data["videos"].append({"id": vid_id, "file_id": file_id, "added_at": int(time.time())})
    data["next_id"] = vid_id + 1
    save_videos(data)
    return vid_id


def delete_video_by_id(vid_id):
    data = load_videos()
    before = len(data["videos"])
    data["videos"] = [v for v in data["videos"] if v["id"] != vid_id]
    if len(data["videos"]) == before:
        return False
    save_videos(data)
    users = load_users()
    total = len(data["videos"])
    changed = False
    for u in users.values():
        idx = u.get("video_index", 0)
        if total == 0:
            u["video_index"] = 0
            changed = True
        elif idx >= total:
            u["video_index"] = total - 1
            changed = True
    if changed:
        save_users(users)
    return True


def send_video_at_index(uid, index):
    video = get_video_by_index(index)
    if video is None:
        return False
    config = load_config()
    timer = config.get("auto_delete_timer", 0)
    try:
        caption = "<b>📹 Video #{}</b>".format(video["id"])
        msg = bot.send_video(uid, video["file_id"], caption=caption, parse_mode="HTML")
        if timer and timer > 0:
            def _delete():
                try:
                    bot.delete_message(uid, msg.message_id)
                except Exception:
                    pass
            t = threading.Timer(timer, _delete)
            t.daemon = True
            t.start()
        return True
    except Exception as e:
        logger.error("Failed to send video to %s: %s", uid, e)
        return False


# ─────────────────────────────────────────────
# GUARDS
# ─────────────────────────────────────────────

def _is_private(msg):
    return msg.chat.type == "private"


def _guard(uid, msg_or_call=None):
    config = load_config()
    if config["maintenance_mode"] and not is_admin(uid):
        if msg_or_call:
            try:
                if hasattr(msg_or_call, "message"):
                    bot.answer_callback_query(msg_or_call.id, "🛠 Bot is under maintenance.", show_alert=True)
                else:
                    bot.send_message(uid, MAINTENANCE_TEXT)
            except Exception:
                pass
        return False
    if is_banned(uid):
        if msg_or_call:
            try:
                if hasattr(msg_or_call, "message"):
                    bot.answer_callback_query(msg_or_call.id, "🚫 You are banned from this bot.", show_alert=True)
                else:
                    bot.send_message(uid, "🚫 You have been banned from this bot.")
            except Exception:
                pass
        return False
    return True


def _needs_agreement(uid):
    users = load_users()
    return not users.get(str(uid), {}).get("agreed", False)


# ─────────────────────────────────────────────
# /start
# ─────────────────────────────────────────────

@bot.message_handler(commands=["start"])
def cmd_start(msg):
    if not _is_private(msg):
        return
    uid = msg.from_user.id
    update_user(uid, username=msg.from_user.username or "", first_name=msg.from_user.first_name or "")
    if not _guard(uid, msg):
        return
    not_joined = check_user_subscriptions(uid)
    if not_joined:
        bot.send_message(uid, "📢 <b>Please join the following channels to use this bot:</b>", reply_markup=verify_keyboard(not_joined))
        return
    if _needs_agreement(uid):
        bot.send_message(uid, DISCLAIMER_TEXT, reply_markup=agree_keyboard())
        return
    bot.send_message(
        uid,
        "👋 Welcome back, <b>{}</b>!\n\nUse the buttons below to get started.".format(msg.from_user.first_name),
        reply_markup=user_keyboard(uid),
    )


# ─────────────────────────────────────────────
# /done  (admin only — exits upload mode)
# ─────────────────────────────────────────────

@bot.message_handler(commands=["done"])
def cmd_done(msg):
    if not _is_private(msg):
        return
    uid = msg.from_user.id
    if not is_admin(uid):
        return
    if get_state(uid) == STATE_UPLOAD:
        clear_state(uid)
        bot.send_message(uid, "✅ Upload session ended.", reply_markup=admin_keyboard())
    else:
        bot.send_message(uid, "No active upload session.")


# ─────────────────────────────────────────────
# CALLBACK QUERIES
# ─────────────────────────────────────────────

@bot.callback_query_handler(func=lambda c: True)
def callback_router(call):
    if not call.message or call.message.chat.type != "private":
        return

    uid  = call.from_user.id
    data = call.data

    # ── Public callbacks ─────────────────────────
    if data == "verify_sub":
        not_joined = check_user_subscriptions(uid)
        if not_joined:
            bot.answer_callback_query(call.id, "❌ You haven't joined all channels yet.", show_alert=True)
            return
        bot.answer_callback_query(call.id, "✅ Verified!")
        try:
            bot.delete_message(uid, call.message.message_id)
        except Exception:
            pass
        if _needs_agreement(uid):
            bot.send_message(uid, DISCLAIMER_TEXT, reply_markup=agree_keyboard())
        else:
            bot.send_message(uid, "✅ Subscriptions verified! Use the buttons below.", reply_markup=user_keyboard(uid))
        return

    if data == "agree":
        update_user(uid, agreed=True)
        bot.answer_callback_query(call.id, "✅ Welcome!")
        try:
            bot.delete_message(uid, call.message.message_id)
        except Exception:
            pass
        bot.send_message(uid, "✅ Thank you for agreeing!\n\nUse the buttons below.", reply_markup=user_keyboard(uid))
        return

    # ── All other callbacks: admin only ──────────
    if not is_admin(uid):
        bot.answer_callback_query(call.id, "⛔ Access denied.", show_alert=True)
        return

    if not _guard(uid, call):
        return

    if data == "fs_toggle":
        config = load_config()
        config["force_subscribe"] = not config["force_subscribe"]
        save_config(config)
        status = "enabled" if config["force_subscribe"] else "disabled"
        bot.answer_callback_query(call.id, "Force Subscribe {}.".format(status))
        try:
            bot.edit_message_reply_markup(uid, call.message.message_id, reply_markup=force_sub_menu_keyboard())
        except Exception:
            pass
        return

    if data == "fs_add":
        set_state(uid, STATE_ADD_CHANNEL)
        bot.answer_callback_query(call.id)
        bot.send_message(uid, "Send the channel <b>@username</b> or forward a message from it.\nType <b>❌ Cancel</b> to abort.", reply_markup=cancel_keyboard())
        return

    if data == "fs_remove":
        set_state(uid, STATE_REMOVE_CH)
        config = load_config()
        if not config["channels"]:
            bot.answer_callback_query(call.id, "No channels configured.")
            return
        bot.answer_callback_query(call.id)
        lines = "\n".join("<code>{}</code> — {}".format(ch["chat_id"], ch.get("name", "Unknown")) for ch in config["channels"])
        bot.send_message(uid, "Current channels:\n{}\n\nSend the <b>Chat ID</b> to remove, or <b>❌ Cancel</b>.".format(lines), reply_markup=cancel_keyboard())
        return

    if data == "fs_list":
        config = load_config()
        if not config["channels"]:
            bot.answer_callback_query(call.id, "No channels configured.")
            return
        lines = "\n".join("• <b>{}</b> — <code>{}</code>".format(ch.get("name", "Unknown"), ch["chat_id"]) for ch in config["channels"])
        bot.answer_callback_query(call.id)
        bot.send_message(uid, "<b>📢 Subscribed Channels:</b>\n{}".format(lines))
        return

    if data in ("maint_on", "maint_off"):
        config = load_config()
        config["maintenance_mode"] = (data == "maint_on")
        save_config(config)
        status = "enabled" if config["maintenance_mode"] else "disabled"
        bot.answer_callback_query(call.id, "Maintenance mode {}.".format(status))
        try:
            bot.edit_message_reply_markup(uid, call.message.message_id, reply_markup=maintenance_menu_keyboard())
        except Exception:
            pass
        return

    if data == "maint_info":
        bot.answer_callback_query(call.id, "Use the buttons below to toggle maintenance mode.", show_alert=True)
        return

    bot.answer_callback_query(call.id)


# ─────────────────────────────────────────────
# MESSAGE ROUTER
# ─────────────────────────────────────────────

@bot.message_handler(content_types=["text", "video", "document", "photo", "audio", "voice"])
def message_router(msg):
    if not _is_private(msg):
        return

    uid   = msg.from_user.id
    text  = (msg.text or "").strip()
    state = get_state(uid)

    if text == "❌ Cancel":
        if is_admin(uid):
            clear_state(uid)
            bot.send_message(uid, "❌ Cancelled.", reply_markup=admin_keyboard())
        else:
            bot.send_message(uid, "❌ Cancelled.", reply_markup=user_keyboard(uid))
        return

    if state == STATE_UPLOAD:
        if not is_admin(uid):
            clear_state(uid)
            return
        if msg.video:
            vid_id = add_video(msg.video.file_id)
            bot.reply_to(msg, "✅ Video saved! <b>ID #{}</b>  |  Total: {}\n\nSend another or type /done to finish.".format(vid_id, get_video_count()))
        elif msg.document and msg.document.mime_type and msg.document.mime_type.startswith("video"):
            vid_id = add_video(msg.document.file_id)
            bot.reply_to(msg, "✅ Video saved! <b>ID #{}</b>  |  Total: {}\n\nSend another or type /done to finish.".format(vid_id, get_video_count()))
        else:
            bot.send_message(uid, "⚠️ Please send a <b>video file</b>. Type /done to finish upload.")
        return

    if state in (STATE_DELETE, STATE_BAN, STATE_UNBAN, STATE_TIMER, STATE_ADD_CHANNEL, STATE_REMOVE_CH):
        if not is_admin(uid):
            clear_state(uid)
            return
        _handle_state_input(uid, msg, state, text)
        return

    if not _guard(uid, msg):
        return

    if _needs_agreement(uid):
        bot.send_message(uid, DISCLAIMER_TEXT, reply_markup=agree_keyboard())
        return

    if is_admin(uid):
        if text == "⚙️ Admin Panel":
            bot.send_message(uid, "⚙️ <b>Admin Panel</b>\nSelect an option:", reply_markup=admin_keyboard())
            return
        if text == "🔙 Back":
            clear_state(uid)
            bot.send_message(uid, "↩️ Back to main menu.", reply_markup=user_keyboard(uid))
            return
        if text == "➕ Add Video":
            set_state(uid, STATE_UPLOAD)
            bot.send_message(uid, "📤 <b>Upload Mode Active</b>\n\nSend videos one by one.\nType /done when finished.", reply_markup=cancel_keyboard())
            return
        if text == "🗑 Delete Video":
            set_state(uid, STATE_DELETE)
            bot.send_message(uid, "🗑 <b>Delete Video</b>\nTotal videos: <b>{}</b>\n\nSend the <b>Video ID</b> to delete.".format(get_video_count()), reply_markup=cancel_keyboard())
            return
        if text == "👥 User Stats":
            _send_stats(uid)
            return
        if text == "🚫 Ban User":
            set_state(uid, STATE_BAN)
            bot.send_message(uid, "🚫 Send the <b>User ID</b> to ban.", reply_markup=cancel_keyboard())
            return
        if text == "✅ Unban User":
            set_state(uid, STATE_UNBAN)
            bot.send_message(uid, "✅ Send the <b>User ID</b> to unban.", reply_markup=cancel_keyboard())
            return
        if text == "⏱ Auto Delete Timer":
            set_state(uid, STATE_TIMER)
            config = load_config()
            current = config.get("auto_delete_timer", 0)
            bot.send_message(
                uid,
                "⏱ <b>Auto Delete Timer</b>\nCurrent: <b>{}s</b> ({})\n\nSend new timer in seconds (0 to disable).".format(
                    current, "disabled" if current == 0 else "enabled"
                ),
                reply_markup=cancel_keyboard(),
            )
            return
        if text == "📢 Force Subscribe":
            bot.send_message(uid, "📢 <b>Force Subscribe Settings</b>", reply_markup=force_sub_menu_keyboard())
            return
        if text == "🛠 Maintenance Mode":
            config = load_config()
            status = "✅ Enabled" if config["maintenance_mode"] else "❌ Disabled"
            bot.send_message(uid, "🛠 <b>Maintenance Mode</b>\nCurrent status: <b>{}</b>".format(status), reply_markup=maintenance_menu_keyboard())
            return

    if text == "🎬 Get Video":
        _send_next_video(uid)
        return
    if text == "⏮ Previous":
        _send_prev_video(uid)
        return
    if text == "📊 Total Videos":
        bot.send_message(uid, "📹 <b>Total Videos Available:</b> {}".format(get_video_count()))
        return
    if text == "ℹ️ Info":
        bot.send_message(uid, INFO_TEXT)
        return

    bot.send_message(uid, "Please use the buttons below.", reply_markup=user_keyboard(uid))


# ─────────────────────────────────────────────
# VIDEO PLAYBACK
# ─────────────────────────────────────────────

def _repair_index(uid):
    users = load_users()
    u     = users.get(str(uid), {})
    idx   = u.get("video_index", 0)
    total = get_video_count()
    if total == 0:
        return -1
    if not isinstance(idx, int) or idx < 0:
        idx = 0
    if idx >= total:
        idx = total - 1
    if idx != u.get("video_index"):
        update_user(uid, video_index=idx)
    return idx


def _send_next_video(uid):
    total = get_video_count()
    if total == 0:
        bot.send_message(uid, "📭 No videos available yet. Check back soon!")
        return
    idx = _repair_index(uid)
    if idx == -1:
        bot.send_message(uid, "📭 No videos available yet.")
        return
    next_idx = idx + 1
    if next_idx >= total:
        bot.send_message(uid, "🎉 You've watched all available videos! More coming soon.\n\n⏮ Use <b>Previous</b> to rewatch earlier ones.")
        return
    if not send_video_at_index(uid, next_idx):
        bot.send_message(uid, "⚠️ Could not load the next video. Please try again.")
        return
    update_user(uid, video_index=next_idx)


def _send_prev_video(uid):
    total = get_video_count()
    if total == 0:
        bot.send_message(uid, "📭 No videos available yet.")
        return
    idx = _repair_index(uid)
    if idx == -1:
        bot.send_message(uid, "📭 No videos available yet.")
        return
    if idx == 0:
        bot.send_message(uid, "⏮ You're already at the first video.")
        send_video_at_index(uid, 0)
        return
    prev_idx = idx - 1
    if not send_video_at_index(uid, prev_idx):
        bot.send_message(uid, "⚠️ Could not load the previous video. Please try again.")
        return
    update_user(uid, video_index=prev_idx)


# ─────────────────────────────────────────────
# STATE INPUT HANDLERS
# ─────────────────────────────────────────────

def _handle_state_input(uid, msg, state, text):
    if state == STATE_DELETE:
        try:
            vid_id = int(text)
        except ValueError:
            bot.send_message(uid, "⚠️ Invalid ID. Send a numeric Video ID.")
            return
        if delete_video_by_id(vid_id):
            clear_state(uid)
            bot.send_message(uid, "✅ Video <b>#{}</b> deleted successfully.".format(vid_id), reply_markup=admin_keyboard())
        else:
            bot.send_message(uid, "❌ Video <b>#{}</b> not found.".format(vid_id))

    elif state == STATE_BAN:
        try:
            target_id = int(text)
        except ValueError:
            bot.send_message(uid, "⚠️ Invalid User ID.")
            return
        if target_id == ADMIN_ID:
            bot.send_message(uid, "❌ Cannot ban the admin.")
            return
        get_user(target_id)
        update_user(target_id, banned=True, ban_reason="Banned by admin")
        clear_state(uid)
        bot.send_message(uid, "🚫 User <code>{}</code> has been banned.".format(target_id), reply_markup=admin_keyboard())
        try:
            bot.send_message(target_id, "🚫 You have been banned from this bot.")
        except Exception:
            pass

    elif state == STATE_UNBAN:
        try:
            target_id = int(text)
        except ValueError:
            bot.send_message(uid, "⚠️ Invalid User ID.")
            return
        update_user(target_id, banned=False, ban_reason="")
        clear_state(uid)
        bot.send_message(uid, "✅ User <code>{}</code> has been unbanned.".format(target_id), reply_markup=admin_keyboard())
        try:
            bot.send_message(target_id, "✅ You have been unbanned. Use /start to continue.")
        except Exception:
            pass

    elif state == STATE_TIMER:
        try:
            seconds = int(text)
            if seconds < 0:
                raise ValueError
        except ValueError:
            bot.send_message(uid, "⚠️ Send a valid non-negative number of seconds.")
            return
        config = load_config()
        config["auto_delete_timer"] = seconds
        save_config(config)
        clear_state(uid)
        status = "{}s".format(seconds) if seconds > 0 else "disabled"
        bot.send_message(uid, "⏱ Auto delete timer set to <b>{}</b>.".format(status), reply_markup=admin_keyboard())

    elif state == STATE_ADD_CHANNEL:
        _process_add_channel(uid, msg, text)

    elif state == STATE_REMOVE_CH:
        try:
            chat_id = int(text)
        except ValueError:
            bot.send_message(uid, "⚠️ Invalid Chat ID.")
            return
        config = load_config()
        before = len(config["channels"])
        config["channels"] = [c for c in config["channels"] if c["chat_id"] != chat_id]
        if len(config["channels"]) == before:
            bot.send_message(uid, "❌ Channel not found.")
        else:
            save_config(config)
            clear_state(uid)
            bot.send_message(uid, "✅ Channel <code>{}</code> removed.".format(chat_id), reply_markup=admin_keyboard())


def _process_add_channel(uid, msg, text):
    if msg.forward_from_chat and msg.forward_from_chat.type == "channel":
        chat     = msg.forward_from_chat
        chat_id  = chat.id
        name     = chat.title or chat.username or str(chat_id)
        username = chat.username or ""
    else:
        username_clean = text.lstrip("@").strip()
        if not username_clean:
            bot.send_message(uid, "⚠️ Send a valid @username or forward from the channel.")
            return
        try:
            chat     = bot.get_chat("@{}".format(username_clean))
            chat_id  = chat.id
            name     = chat.title or username_clean
            username = chat.username or username_clean
        except Exception as e:
            bot.send_message(uid, "❌ Could not find channel: <code>{}</code>\n\nMake sure the bot is an admin of that channel.".format(e))
            return

    config = load_config()
    if any(c["chat_id"] == chat_id for c in config["channels"]):
        bot.send_message(uid, "ℹ️ Channel already in the list.")
        return

    invite_link = ""
    try:
        invite_link = bot.get_chat(chat_id).invite_link or ""
    except Exception:
        pass

    config["channels"].append({"chat_id": chat_id, "name": name, "username": username, "invite_link": invite_link})
    save_config(config)
    clear_state(uid)
    bot.send_message(uid, "✅ Channel <b>{}</b> added to force subscribe list.".format(name), reply_markup=admin_keyboard())


# ─────────────────────────────────────────────
# ADMIN HELPERS
# ─────────────────────────────────────────────

def _send_stats(uid):
    users  = load_users()
    total  = len(users)
    banned = sum(1 for u in users.values() if u.get("banned", False))
    active = total - banned
    videos = get_video_count()
    bot.send_message(
        uid,
        "📊 <b>Bot Statistics</b>\n\n"
        "👥 Total Users:   <b>{}</b>\n"
        "✅ Active Users:  <b>{}</b>\n"
        "🚫 Banned Users:  <b>{}</b>\n"
        "📹 Total Videos:  <b>{}</b>".format(total, active, banned, videos),
    )


# ─────────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────────

if __name__ == "__main__":
    init_storage()
    logger.info("Bot starting. Admin ID: %s", ADMIN_ID)

    while True:
        try:
            logger.info("Polling started.")
            bot.infinity_polling(
                timeout=30,
                long_polling_timeout=30,
                logger_level=logging.WARNING,
                allowed_updates=["message", "callback_query"],
                skip_pending=True,
            )
        except Exception as e:
            logger.error("Polling crashed: %s — restarting in 5s.", e)
            time.sleep(5)
