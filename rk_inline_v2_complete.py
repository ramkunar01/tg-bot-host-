from datetime import datetime, timezone
import io
import logging
import os
import re
import sqlite3
import time
import urllib.parse
from telegram import (
    Update,
    ReplyKeyboardRemove,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
)
from telegram.constants import ParseMode
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ChatJoinRequestHandler,
    ChatMemberHandler,
    ContextTypes,
    filters,
)

try:
    from telethon import TelegramClient
    from telethon.sessions import StringSession
    from telethon.errors import FloodWaitError, SessionPasswordNeededError
    TELETHON_AVAILABLE = True
except ImportError:
    TELETHON_AVAILABLE = False

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

BOT_TOKEN = "9278426211:AAGUejg-i-CZqsw_xT4nHM7I5Ay_Cyf2fVk"
OWNER_ID = 8874154664
SUPPORT_ID = "@live_x9"
LOG_CHANNEL_ID = -1004363986045
LOG_CHANNEL_LINK = "https://t.me/updatex_live"
DB_PATH = "vip_number_bot.db"
FIXED_QR_FILES = ["phonepe_qr.png", "phonepe_qr.jpg", "phonepe_qr.jpeg", "qr.png", "qr.jpg"]

DEFAULT_API_ID = int(os.environ.get("TG_API_ID", "32148219") or "32148219")
DEFAULT_API_HASH = os.environ.get(
    "TG_API_HASH", "fc22eafa0408d4b173e76d5b6af94c98"
)

MIN_DEPOSIT = 10.0
MAX_DEPOSIT = 1000.0

MENU_BUTTONS = {
    "BUY ACCOUNT",
    "ADD BALANCE",
    "MY WALLET",
    "MY ACCOUNTS",
    "REFER & EARN",
    "SUPPORT",
    "ADMIN PANEL",
}

COUNTRY_PREFIX_MAP = [
    ("+1", "USA / Canada"),
    ("+7", "Russia / Kazakhstan"),
    ("+20", "Egypt"),
    ("+27", "South Africa"),
    ("+30", "Greece"),
    ("+31", "Netherlands"),
    ("+32", "Belgium"),
    ("+33", "France"),
    ("+34", "Spain"),
    ("+36", "Hungary"),
    ("+39", "Italy"),
    ("+40", "Romania"),
    ("+41", "Switzerland"),
    ("+43", "Austria"),
    ("+44", "UK"),
    ("+45", "Denmark"),
    ("+46", "Sweden"),
    ("+47", "Norway"),
    ("+48", "Poland"),
    ("+49", "Germany"),
    ("+51", "Peru"),
    ("+52", "Mexico"),
    ("+53", "Cuba"),
    ("+54", "Argentina"),
    ("+55", "Brazil"),
    ("+56", "Chile"),
    ("+57", "Colombia"),
    ("+58", "Venezuela"),
    ("+60", "Malaysia"),
    ("+61", "Australia"),
    ("+62", "Indonesia"),
    ("+63", "Philippines"),
    ("+64", "New Zealand"),
    ("+65", "Singapore"),
    ("+66", "Thailand"),
    ("+81", "Japan"),
    ("+82", "South Korea"),
    ("+84", "Vietnam"),
    ("+86", "China"),
    ("+90", "Turkey"),
    ("+91", "India"),
    ("+92", "Pakistan"),
    ("+93", "Afghanistan"),
    ("+94", "Sri Lanka"),
    ("+95", "Myanmar"),
    ("+98", "Iran"),
    ("+212", "Morocco"),
    ("+213", "Algeria"),
    ("+216", "Tunisia"),
    ("+234", "Nigeria"),
    ("+254", "Kenya"),
    ("+351", "Portugal"),
    ("+353", "Ireland"),
    ("+358", "Finland"),
    ("+370", "Lithuania"),
    ("+371", "Latvia"),
    ("+372", "Estonia"),
    ("+380", "Ukraine"),
    ("+420", "Czechia"),
    ("+852", "Hong Kong"),
    ("+855", "Cambodia"),
    ("+880", "Bangladesh"),
    ("+966", "Saudi Arabia"),
    ("+971", "UAE"),
    ("+972", "Israel"),
    ("+974", "Qatar"),
    ("+977", "Nepal"),
    ("+994", "Azerbaijan"),
    ("+998", "Uzbekistan"),
]


def detect_country_from_phone(phone: str) -> str:
    cleaned = re.sub(r"[^\d+]", "", phone or "")
    if not cleaned.startswith("+"):
        cleaned = "+" + cleaned
    for code, country in sorted(COUNTRY_PREFIX_MAP, key=lambda x: -len(x[0])):
        if cleaned.startswith(code):
            return country
    return f"Code {cleaned[:4]}"


def init_db():
    conn = sqlite3.connect(DB_PATH, timeout=30.0)
    cur = conn.cursor()
    cur.execute("PRAGMA journal_mode=WAL;")
    cur.execute("PRAGMA busy_timeout=30000;")
    cur.execute("PRAGMA synchronous=NORMAL;")

    cur.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)")
    cur.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            first_name TEXT,
            balance REAL DEFAULT 0.0,
            referrals INTEGER DEFAULT 0,
            referred_by INTEGER,
            is_banned INTEGER DEFAULT 0
        )
    """)
    try:
        cur.execute("ALTER TABLE users ADD COLUMN is_banned INTEGER DEFAULT 0")
    except sqlite3.OperationalError:
        pass
    try:
        cur.execute("ALTER TABLE users ADD COLUMN is_verified INTEGER DEFAULT 0")
    except sqlite3.OperationalError:
        pass

    cur.execute("CREATE TABLE IF NOT EXISTS admins (user_id INTEGER PRIMARY KEY)")
    cur.execute("""
        CREATE TABLE IF NOT EXISTS channels (
            chat_id TEXT PRIMARY KEY,
            title TEXT,
            invite_link TEXT,
            is_request_only INTEGER DEFAULT 0
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS join_requests (
            chat_id TEXT,
            user_id INTEGER,
            status TEXT DEFAULT 'PENDING',
            PRIMARY KEY (chat_id, user_id)
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS accounts_stock (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            country TEXT DEFAULT 'Unknown',
            category TEXT DEFAULT 'CHEAP',
            price REAL DEFAULT 15.0,
            phone TEXT UNIQUE,
            two_fa_password TEXT DEFAULT '',
            session_string TEXT DEFAULT '',
            api_id INTEGER DEFAULT 0,
            api_hash TEXT DEFAULT '',
            status TEXT DEFAULT 'AVAILABLE'
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            country TEXT,
            category TEXT,
            price REAL,
            phone TEXT,
            otp TEXT DEFAULT '',
            two_fa_password TEXT DEFAULT '',
            session_string TEXT DEFAULT '',
            api_id INTEGER DEFAULT 0,
            api_hash TEXT DEFAULT '',
            status TEXT DEFAULT 'ACTIVE',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS utr_payments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            utr TEXT UNIQUE,
            user_id INTEGER,
            amount REAL,
            status TEXT DEFAULT 'PENDING_ADMIN',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    try:
        cur.execute("ALTER TABLE utr_payments ADD COLUMN photo_file_id TEXT DEFAULT ''")
    except sqlite3.OperationalError:
        pass

    defaults = {
        "referral_amount": "1",
        "upi_id": "ramsundarx@fam",
        "qr_note": "Ramsundar Lodhi (ramsundarx@fam) QR / UPI ID par payment karke UTR aur Screenshot dono bhejein.",
        "min_deposit": str(MIN_DEPOSIT),
        "max_deposit": str(MAX_DEPOSIT),
        "maintenance_mode": "0",
    }
    for k, v in defaults.items():
        cur.execute("INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)", (k, v))

    cur.execute("UPDATE settings SET value = 'ramsundarx@fam' WHERE key = 'upi_id' AND value = 'merchant@upi'")
    cur.execute("INSERT OR IGNORE INTO admins (user_id) VALUES (?)", (OWNER_ID,))
    conn.commit()
    conn.close()


def db_query(query, params=(), fetch=None):
    conn = sqlite3.connect(DB_PATH, timeout=30.0)
    cur = conn.cursor()
    cur.execute("PRAGMA busy_timeout=30000;")
    cur.execute(query, params)
    res = None
    if fetch == "one":
        res = cur.fetchone()
    elif fetch == "all":
        res = cur.fetchall()
    conn.commit()
    conn.close()
    return res


def get_setting(key: str, default: str = "") -> str:
    row = db_query("SELECT value FROM settings WHERE key = ?", (key,), fetch="one")
    return str(row[0]) if row and row[0] is not None else default


def get_setting_float(key: str, default: float) -> float:
    raw = get_setting(key, str(default)).strip()
    try:
        return float(raw)
    except ValueError:
        return default


def set_setting(key: str, value: str):
    db_query("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (key, str(value)))


def fmt_inr(val: float) -> str:
    if abs(val - round(val)) < 1e-9:
        return f"₹{int(round(val))}"
    return f"₹{val:.2f}".rstrip("0").rstrip(".")


def is_admin(user_id: int) -> bool:
    if user_id == OWNER_ID:
        return True
    row = db_query("SELECT user_id FROM admins WHERE user_id = ?", (user_id,), fetch="one")
    return row is not None


def is_user_banned(user_id: int) -> bool:
    if user_id == OWNER_ID:
        return False
    row = db_query("SELECT is_banned FROM users WHERE user_id = ?", (user_id,), fetch="one")
    return bool(row and row[0] == 1)


def is_maintenance_on() -> bool:
    return get_setting("maintenance_mode", "0").strip() == "1"


def is_valid_tg_url(url: str) -> bool:
    if not url:
        return False
    u = url.strip()
    return u.startswith("https://t.me/") or u.startswith("http://t.me/")


def get_all_admin_ids() -> list[int]:
    rows = db_query("SELECT user_id FROM admins", fetch="all")
    ids = {OWNER_ID}
    for r in rows:
        if r and r[0]:
            ids.add(int(r[0]))
    return list(ids)


async def check_access_allowed(update: Update) -> bool:
    user = update.effective_user
    if not user:
        return False
    if is_user_banned(user.id):
        msg = "🚫 <b>Aapka account ban kar diya gaya hai.</b>"
        if update.callback_query:
            await update.callback_query.message.reply_text(msg, parse_mode=ParseMode.HTML)
        elif update.message:
            await update.message.reply_text(msg, parse_mode=ParseMode.HTML)
        return False

    if is_maintenance_on() and not is_admin(user.id):
        msg = "🛠️ <b>Bot abhi Maintenance Mode mein hai.</b>\nKuch der baad try karein."
        if update.callback_query:
            await update.callback_query.message.reply_text(msg, parse_mode=ParseMode.HTML)
        elif update.message:
            await update.message.reply_text(msg, parse_mode=ParseMode.HTML)
        return False
    return True


async def send_log_event(context: ContextTypes.DEFAULT_TYPE, title: str, lines: list[str]):
    text = (
        f"<b>{title}</b>\n"
        "━━━━━━━━━━━━━━━━━━━━\n"
        + "\n".join(lines)
        + f"\n🕒 <b>Time:</b> <code>{datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')} UTC</code>"
    )
    try:
        await context.bot.send_message(
            chat_id=LOG_CHANNEL_ID,
            text=text,
            parse_mode=ParseMode.HTML,
            disable_web_page_preview=True,
        )
    except Exception as e:
        logger.warning(f"Failed to send log to {LOG_CHANNEL_ID}: {e}")


async def ensure_user_and_notify(
    user, context: ContextTypes.DEFAULT_TYPE, referred_by=None
):
    existing = db_query("SELECT user_id FROM users WHERE user_id = ?", (user.id,), fetch="one")
    if not existing:
        ref_id = referred_by if (referred_by and referred_by != user.id) else None
        init_verified = 1 if is_admin(user.id) else 0
        db_query(
            "INSERT INTO users (user_id, username, first_name, balance, referred_by, is_banned, is_verified) VALUES (?, ?, ?, 0.0, ?, 0, ?)",
            (user.id, user.username or "", user.first_name or "User", ref_id, init_verified),
        )
        if ref_id and not is_user_banned(ref_id):
            ref_user = db_query("SELECT user_id FROM users WHERE user_id = ?", (ref_id,), fetch="one")
            if ref_user:
                ref_amt = get_setting_float("referral_amount", 1.0)
                db_query(
                    "UPDATE users SET balance = ROUND(balance + ?, 2), referrals = referrals + 1 WHERE user_id = ?",
                    (ref_amt, ref_id),
                )
                updated = db_query(
                    "SELECT balance, referrals FROM users WHERE user_id = ?", (ref_id,), fetch="one"
                )
                new_bal, new_refs = updated if updated else (ref_amt, 1)
                mention = f"@{user.username}" if user.username else user.first_name
                notif = (
                    "🎉 <b>NEW REFERRAL REWARD!</b>\n"
                    "━━━━━━━━━━━━━━━━━━━━\n"
                    f"👤 <b>User :</b> {mention} (<code>{user.id}</code>)\n"
                    f"💵 <b>Credited :</b> +{fmt_inr(ref_amt)}\n"
                    f"💰 <b>Wallet Balance :</b> {fmt_inr(float(new_bal))}\n"
                    f"👥 <b>Total Referrals :</b> {new_refs}\n"
                    "━━━━━━━━━━━━━━━━━━━━"
                )
                try:
                    await context.bot.send_message(chat_id=ref_id, text=notif, parse_mode=ParseMode.HTML)
                except Exception as e:
                    logger.warning(f"Referral notification failed for {ref_id}: {e}")
                await send_log_event(
                    context,
                    "🔔 NEW REFERRAL",
                    [
                        f"👤 <b>New User:</b> {mention} (<code>{user.id}</code>)",
                        f"🎯 <b>Referred By:</b> <code>{ref_id}</code>",
                        f"💵 <b>Bonus Credited:</b> <code>{fmt_inr(ref_amt)}</code>",
                        f"👥 <b>Referrer Total Refs:</b> <code>{new_refs}</code>",
                    ],
                )
    else:
        db_query(
            "UPDATE users SET username = ?, first_name = ? WHERE user_id = ?",
            (user.username or "", user.first_name or "User", user.id),
        )


def main_inline_keyboard(user_id: int) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton("🛒 𝗕𝗨𝗬 𝗔𝗖𝗖𝗢𝗨𝗡𝗧", callback_data="nav:buy"),
            InlineKeyboardButton("💳 𝗔𝗗𝗗 𝗕𝗔𝗟𝗔𝗡𝗖𝗘", callback_data="nav:add_bal"),
        ],
        [
            InlineKeyboardButton("💰 𝗠𝗬 𝗪𝗔𝗟𝗟𝗘𝗧", callback_data="nav:wallet"),
            InlineKeyboardButton("📦 𝗠𝗬 𝗔𝗖𝗖𝗢𝗨𝗡𝗧𝗦", callback_data="nav:accounts"),
        ],
        [
            InlineKeyboardButton("🎁 𝗥𝗘𝗙𝗘𝗥 & 𝗘𝗔𝗥𝗡", callback_data="nav:refer"),
            InlineKeyboardButton("💬 𝗦𝗨𝗣𝗣𝗢𝗥𝗧", callback_data="nav:support"),
        ],
    ]
    if is_admin(user_id):
        rows.append([InlineKeyboardButton("🛠️ 𝗔𝗗𝗠𝗜𝗡 𝗣𝗔𝗡𝗘𝗟", callback_data="nav:admin")])
    return InlineKeyboardMarkup(rows)


def back_home_keyboard(user_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🏠 𝗕𝗔𝗖𝗞 𝗧𝗢 𝗠𝗘𝗡𝗨", callback_data="nav:home")]
    ])


def build_home_dashboard(user_id: int, first_name: str) -> tuple[str, InlineKeyboardMarkup]:
    row = db_query(
        "SELECT balance, referrals FROM users WHERE user_id = ?", (user_id,), fetch="one"
    )
    bal, refs = row if row else (0.0, 0)
    orders_cnt = db_query(
        "SELECT COUNT(*) FROM orders WHERE user_id = ?", (user_id,), fetch="one"
    )[0]
    cheap_cnt = db_query(
        "SELECT COUNT(*) FROM accounts_stock WHERE status = 'AVAILABLE' AND category = 'CHEAP'",
        fetch="one",
    )[0]
    good_cnt = db_query(
        "SELECT COUNT(*) FROM accounts_stock WHERE status = 'AVAILABLE' AND category = 'GOOD'",
        fetch="one",
    )[0]

    text = (
        f"✨ <b>𝗪𝗘𝗟𝗖𝗢𝗠𝗘, {first_name}!</b> ✨\n"
        "━━━━━━━━━━━━━━━━━━━━━━━━\n"
        "⚡ <b>𝗧𝗚 𝗔𝗖𝗖𝗢𝗨𝗡𝗧 𝗦𝗧𝗢𝗥𝗘 — 𝗜𝗡𝗦𝗧𝗔𝗡𝗧 & 𝗟𝗜𝗩𝗘 𝗢𝗧𝗣</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━━━\n\n"
        f"💰 <b>𝗪𝗮𝗹𝗹𝗲𝘁 𝗕𝗮𝗹𝗮𝗻𝗰𝗲 :</b> <code>{fmt_inr(float(bal))}</code>\n"
        f"📦 <b>𝗠𝘆 𝗔𝗰𝗰𝗼𝘂𝗻𝘁𝘀 :</b> <code>{orders_cnt}</code>\n"
        f"👥 <b>𝗧𝗼𝘁𝗮𝗹 𝗥𝗲𝗳𝗲𝗿𝘀 :</b> <code>{refs}</code>\n\n"
        f"🔥 <b>𝗖𝗵𝗲𝗮𝗽 𝗦𝘁𝗼𝗰𝗸 :</b> <code>{cheap_cnt}</code>   |   💎 <b>𝗚𝗼𝗼𝗱 𝗦𝘁𝗼𝗰𝗸 :</b> <code>{good_cnt}</code>\n"
        "━━━━━━━━━━━━━━━━━━━━━━━━\n"
        "👇 <i>Neeche diye gaye buttons se apna option chunein:</i>"
    )
    return text, main_inline_keyboard(user_id)


def admin_panel_keyboard() -> InlineKeyboardMarkup:
    m_status = "ON" if is_maintenance_on() else "OFF"
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton("📱 LOGIN / ADD ACCOUNT", callback_data="adm_login_start"),
            InlineKeyboardButton("📦 VIEW / DEL STOCK", callback_data="adm_stock_menu"),
        ],
        [
            InlineKeyboardButton("💵 ADD BALANCE", callback_data="adm_add_bal"),
            InlineKeyboardButton("➖ DEDUCT BALANCE", callback_data="adm_ded_bal"),
        ],
        [
            InlineKeyboardButton("🚫 BAN USER", callback_data="adm_ban_user"),
            InlineKeyboardButton("✅ UNBAN USER", callback_data="adm_unban_user"),
        ],
        [
            InlineKeyboardButton(f"🛠️ MAINTENANCE: {m_status}", callback_data="adm_toggle_maint"),
            InlineKeyboardButton("🎯 SET REFER ₹", callback_data="adm_set_ref"),
        ],
        [
            InlineKeyboardButton("🏦 SET UPI / QR NOTE", callback_data="adm_set_upi"),
            InlineKeyboardButton("🖼️ SET QR", callback_data="adm_set_qr"),
        ],
        [
            InlineKeyboardButton("🗑️ REMOVE QR", callback_data="adm_rem_qr"),
            InlineKeyboardButton("➕ ADD CHANNEL", callback_data="adm_add_ch"),
        ],
        [
            InlineKeyboardButton("🗑️ REMOVE CHANNEL", callback_data="adm_rem_ch_list"),
            InlineKeyboardButton("👑 ADD ADMIN", callback_data="adm_add_admin"),
        ],
        [
            InlineKeyboardButton("🚫 REMOVE ADMIN", callback_data="adm_rem_admin"),
            InlineKeyboardButton("👥 TOTAL USERS", callback_data="adm_total_users"),
        ],
        [
            InlineKeyboardButton("🏠 MAIN MENU", callback_data="nav:home"),
        ],
    ])


LAST_OTP_REQUEST_TS = {}


async def cleanup_login_client(context: ContextTypes.DEFAULT_TYPE):
    client = context.user_data.pop("login_client", None)
    if client:
        try:
            await client.disconnect()
        except Exception:
            pass


async def start_telethon_login_otp(
    context: ContextTypes.DEFAULT_TYPE, phone: str, api_id: int, api_hash: str
) -> tuple[bool, str]:
    if not TELETHON_AVAILABLE:
        return False, "Telethon install nahi hai (pip install telethon)."
    if not api_id or not api_hash:
        return False, "API_ID ya API_HASH missing hai."

    now_ts = time.time()
    prev_ts = LAST_OTP_REQUEST_TS.get(phone, 0.0)
    if now_ts - prev_ts < 20.0:
        wait_left = int(20.0 - (now_ts - prev_ts)) + 1
        return False, f"Same number par jaldi OTP request na karein. {wait_left}s baad try karein."

    await cleanup_login_client(context)
    client = TelegramClient(
        StringSession(),
        api_id,
        api_hash,
        connection_retries=3,
        retry_delay=1,
    )
    try:
        await client.connect()
        sent = await client.send_code_request(phone)
        LAST_OTP_REQUEST_TS[phone] = time.time()
        delivery_type = type(sent.type).__name__ if getattr(sent, "type", None) else "Code"
        context.user_data["login_client"] = client
        context.user_data["login_phone"] = phone
        context.user_data["login_phone_code_hash"] = sent.phone_code_hash
        context.user_data["login_api_id"] = api_id
        context.user_data["login_api_hash"] = api_hash
        return True, f"OTP sent ({delivery_type})"
    except FloodWaitError as e:
        try:
            await client.disconnect()
        except Exception:
            pass
        return False, f"Telegram FloodWait: {e.seconds}s baad try karein."
    except Exception as e:
        try:
            await client.disconnect()
        except Exception:
            pass
        return False, str(e)


async def complete_telethon_login_otp(
    context: ContextTypes.DEFAULT_TYPE, otp_code: str
) -> tuple[str, str]:
    client = context.user_data.get("login_client")
    phone = context.user_data.get("login_phone", "")
    phone_hash = context.user_data.get("login_phone_code_hash", "")
    if not client:
        return "ERROR", "Login session expire ho gaya. Dobara shuru karein."

    cleaned_otp = re.sub(r"\D", "", otp_code or "")
    if not cleaned_otp:
        return "ERROR", "Sahi OTP code bhejein."

    try:
        await client.sign_in(phone=phone, code=cleaned_otp, phone_code_hash=phone_hash)
        sess_str = client.session.save()
        await cleanup_login_client(context)
        return "SUCCESS", sess_str
    except SessionPasswordNeededError:
        return "NEED_2FA", "2FA required"
    except Exception as e:
        await cleanup_login_client(context)
        return "ERROR", str(e)


async def complete_telethon_login_2fa(
    context: ContextTypes.DEFAULT_TYPE, password: str
) -> tuple[str, str]:
    client = context.user_data.get("login_client")
    if not client:
        return "ERROR", "Login session expire ho gaya. Dobara shuru karein."

    try:
        await client.sign_in(password=password)
        sess_str = client.session.save()
        await cleanup_login_client(context)
        return "SUCCESS", sess_str
    except Exception as e:
        await cleanup_login_client(context)
        return "ERROR", str(e)


async def validate_and_connect_session(
    session_string: str, api_id: int, api_hash: str
) -> tuple[bool, str, str]:
    if not TELETHON_AVAILABLE:
        return False, "Telethon install nahi hai (pip install telethon).", ""

    sess = (session_string or "").strip()
    if not sess:
        return False, "Session string khali hai.", ""

    client = TelegramClient(StringSession(sess), api_id, api_hash)
    try:
        await client.connect()
        if not await client.is_user_authorized():
            return False, "Session authorized nahi hai ya expire ho chuka hai.", ""
        me = await client.get_me()
        phone_from_me = f"+{me.phone}" if getattr(me, "phone", None) else ""
        return True, "Valid session", phone_from_me
    except Exception as e:
        return False, f"Session check failed: {e}", ""
    finally:
        try:
            await client.disconnect()
        except Exception:
            pass


async def fetch_live_5digit_otp(
    order_id: int, phone: str, current_otp: str, session_string: str, api_id: int, api_hash: str
) -> str:
    use_api_id = api_id or DEFAULT_API_ID
    use_api_hash = api_hash or DEFAULT_API_HASH
    latest_code = ""

    if TELETHON_AVAILABLE and use_api_id and use_api_hash and session_string:
        client = TelegramClient(StringSession(session_string), use_api_id, use_api_hash)
        try:
            await client.connect()
            if await client.is_user_authorized():
                messages = await client.get_messages(777000, limit=10)
                now_utc = datetime.now(timezone.utc)
                for msg in messages:
                    txt = msg.message or ""
                    match = re.search(r"\b(\d{5})\b", txt)
                    if match:
                        candidate = match.group(1)
                        if msg.date:
                            age_sec = (now_utc - msg.date.astimezone(timezone.utc)).total_seconds()
                            if age_sec <= 600:
                                latest_code = candidate
                                break
                        if not latest_code:
                            latest_code = candidate

                if latest_code:
                    db_query("UPDATE orders SET otp = ? WHERE id = ?", (latest_code, order_id))
                    return latest_code
        except Exception as e:
            logger.warning(f"Live 5-digit OTP fetch error ({phone}): {e}")
        finally:
            try:
                await client.disconnect()
            except Exception:
                pass

    return (current_otp or "").strip()


def build_force_join_markup(missing: list[tuple[str, str, str, int]]) -> InlineKeyboardMarkup:
    buttons = []
    for title, link, cid_str, is_req_only in missing:
        url = (link or "").strip()
        if not url and cid_str.startswith("@"):
            url = f"https://t.me/{cid_str.lstrip('@')}"
        if is_valid_tg_url(url):
            btn_label = (
                f"📩 Request Join: {title}"
                if is_req_only == 1
                else f"⚡ Instant Join: {title}"
            )
            buttons.append([InlineKeyboardButton(btn_label, url=url)])
    buttons.append([InlineKeyboardButton("✅ Joined / Check Again", callback_data="check_join")])
    return InlineKeyboardMarkup(buttons)


async def handle_join_request(update: Update, context: ContextTypes.DEFAULT_TYPE):
    req = update.chat_join_request
    if not req:
        return
    chat_id_str = str(req.chat.id)
    user_id = req.from_user.id
    db_query(
        "INSERT OR REPLACE INTO join_requests (chat_id, user_id, status) VALUES (?, ?, 'PENDING')",
        (chat_id_str, user_id),
    )


async def handle_chat_member_update(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Instantly react when a user leaves/gets kicked from a force-join channel."""
    cmu = update.chat_member
    if not cmu:
        return
    chat_id_str = str(cmu.chat.id)
    target_user = cmu.new_chat_member.user
    if not target_user or target_user.is_bot or is_admin(target_user.id):
        return

    new_status = cmu.new_chat_member.status
    old_status = cmu.old_chat_member.status if cmu.old_chat_member else ""

    ch_row = db_query(
        "SELECT chat_id, title, invite_link, is_request_only FROM channels WHERE chat_id = ?",
        (chat_id_str,),
        fetch="one",
    )
    if not ch_row:
        return

    _, title, invite_link, is_req_only = ch_row

    # User left or was kicked/banned -> immediately revoke pending status & alert user
    if new_status in ("left", "kicked") and old_status in ("member", "administrator", "creator", "restricted"):
        db_query(
            "DELETE FROM join_requests WHERE chat_id = ? AND user_id = ?",
            (chat_id_str, target_user.id),
        )
        db_query(
            "UPDATE users SET is_verified = 0 WHERE user_id = ?",
            (target_user.id,),
        )
        markup = build_force_join_markup([(title, invite_link, chat_id_str, is_req_only)])
        warn_text = (
            "🚨 <b>FORCE-JOIN ALERT!</b>\n"
            "━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"⚠️ Aapne <b>{title}</b> channel leave kar diya hai!\n\n"
            "Bot ka access dobara chalu karne ke liye neeche diye gaye button se "
            "channel dobara join karein aur <b>Joined / Check Again</b> dabayein."
        )
        try:
            await context.bot.send_message(
                chat_id=target_user.id,
                text=warn_text,
                parse_mode=ParseMode.HTML,
                reply_markup=markup,
            )
        except Exception as e:
            logger.debug(f"Could not DM user {target_user.id} on leave: {e}")


async def check_force_join(update: Update, context: ContextTypes.DEFAULT_TYPE) -> bool:
    user_id = update.effective_user.id
    if is_admin(user_id):
        db_query("UPDATE users SET is_verified = 1 WHERE user_id = ?", (user_id,))
        return True

    channels = db_query(
        "SELECT chat_id, title, invite_link, is_request_only FROM channels", fetch="all"
    )
    if not channels:
        db_query("UPDATE users SET is_verified = 1 WHERE user_id = ?", (user_id,))
        return True

    missing = []
    for chat_id_str, title, invite_link, is_req_only in channels:
        ok = False
        if is_req_only == 1:
            # Strict Request-Only Mode: ONLY pending join request counts as valid
            row = db_query(
                "SELECT status FROM join_requests WHERE chat_id = ? AND user_id = ? AND status = 'PENDING'",
                (chat_id_str, user_id),
                fetch="one",
            )
            if row:
                ok = True
        else:
            # Instant Join Mode (Public or Private channel): user must currently be an active member
            try:
                cid = int(chat_id_str) if chat_id_str.lstrip("-").isdigit() else chat_id_str
                member = await context.bot.get_chat_member(chat_id=cid, user_id=user_id)
                if member.status in ("member", "administrator", "creator", "restricted"):
                    ok = True
            except Exception:
                ok = False

        if not ok:
            missing.append((title, invite_link, chat_id_str, int(is_req_only or 0)))

    if missing:
        db_query("UPDATE users SET is_verified = 0 WHERE user_id = ?", (user_id,))
        markup = build_force_join_markup(missing)
        msg = (
            "⚠️ <b>𝗖𝗛𝗔𝗡𝗡𝗘𝗟 𝗩𝗘𝗥𝗜𝗙𝗜𝗖𝗔𝗧𝗜𝗢𝗡 𝗥𝗘𝗤𝗨𝗜𝗥𝗘𝗗!</b>\n"
            "━━━━━━━━━━━━━━━━━━━━━━━━\n"
            "Bot use karne ke liye pehle sabhi channels join karein:\n"
            "• <b>⚡ Instant Join :</b> Direct channel join karein\n"
            "• <b>📩 Request Join :</b> Join request bhejein (Pending request zaroori hai)\n\n"
            "👇 <i>Complete karke neeche Check button dabayein:</i>"
        )
        if update.callback_query:
            await update.callback_query.message.reply_text(
                msg, parse_mode=ParseMode.HTML, reply_markup=markup
            )
        elif update.message:
            await update.message.reply_text(
                msg, parse_mode=ParseMode.HTML, reply_markup=markup
            )
        return False
    db_query("UPDATE users SET is_verified = 1 WHERE user_id = ?", (user_id,))
    return True


async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await check_access_allowed(update):
        return

    user = update.effective_user
    referred_by = None
    if context.args and context.args[0].startswith("ref_"):
        ref_raw = context.args[0][4:]
        if ref_raw.isdigit():
            referred_by = int(ref_raw)

    await ensure_user_and_notify(user, context, referred_by=referred_by)

    # Clear any old bottom reply keyboard silently if present
    try:
        rm_msg = await update.message.reply_text("⚡", reply_markup=ReplyKeyboardRemove())
        await rm_msg.delete()
    except Exception:
        pass

    if not await check_force_join(update, context):
        return

    text, markup = build_home_dashboard(user.id, user.first_name or "User")
    await update.message.reply_text(
        text, parse_mode=ParseMode.HTML, reply_markup=markup
    )


async def send_my_wallet(target_msg, user_id: int, edit: bool = False):
    row = db_query("SELECT balance, referrals FROM users WHERE user_id = ?", (user_id,), fetch="one")
    bal, refs = row if row else (0.0, 0)
    bought = db_query("SELECT COUNT(*) FROM orders WHERE user_id = ?", (user_id,), fetch="one")[0]
    txt = (
        "💰 <b>𝗠𝗬 𝗪𝗔𝗟𝗟𝗘𝗧</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"🆔 <b>User ID :</b> <code>{user_id}</code>\n"
        f"💵 <b>Available Balance :</b> <code>{fmt_inr(float(bal))}</code>\n"
        f"🛒 <b>Accounts Bought :</b> <code>{bought}</code>\n"
        f"👥 <b>Total Referrals :</b> <code>{refs}</code>\n"
        "━━━━━━━━━━━━━━━━━━━━━━━━"
    )
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("💳 𝗔𝗗𝗗 𝗕𝗔𝗟𝗔𝗡𝗖𝗘", callback_data="nav:add_bal")],
        [InlineKeyboardButton("🏠 𝗕𝗔𝗖𝗞 𝗧𝗢 𝗠𝗘𝗡𝗨", callback_data="nav:home")],
    ])
    if edit:
        await target_msg.edit_text(txt, parse_mode=ParseMode.HTML, reply_markup=kb)
    else:
        await target_msg.reply_text(txt, parse_mode=ParseMode.HTML, reply_markup=kb)


async def send_refer_earn(target_msg, context: ContextTypes.DEFAULT_TYPE, user_id: int, edit: bool = False):
    ref_amt = get_setting_float("referral_amount", 1.0)
    bot_user = (await context.bot.get_me()).username
    link = f"https://t.me/{bot_user}?start=ref_{user_id}"
    txt = (
        "🎁 <b>𝗥𝗘𝗙𝗘𝗥 & 𝗘𝗔𝗥𝗡</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"💵 <b>Per Referral Reward :</b> <code>{fmt_inr(ref_amt)}</code> (Instant Wallet)\n\n"
        f"🔗 <b>Your Referral Link :</b>\n<code>{link}</code>\n"
        "━━━━━━━━━━━━━━━━━━━━━━━━"
    )
    kb = back_home_keyboard(user_id)
    if edit:
        await target_msg.edit_text(txt, parse_mode=ParseMode.HTML, reply_markup=kb)
    else:
        await target_msg.reply_text(txt, parse_mode=ParseMode.HTML, reply_markup=kb)


async def send_support(target_msg, user_id: int, edit: bool = False):
    txt = (
        "💬 <b>𝗖𝗨𝗦𝗧𝗢𝗠𝗘𝗥 𝗦𝗨𝗣𝗣𝗢𝗥𝗧</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"📩 <b>Admin Contact :</b> {SUPPORT_ID}\n"
        "⏰ <i>Kisi bhi issue ke liye message karein.</i>"
    )
    kb = back_home_keyboard(user_id)
    if edit:
        await target_msg.edit_text(txt, parse_mode=ParseMode.HTML, reply_markup=kb)
    else:
        await target_msg.reply_text(txt, parse_mode=ParseMode.HTML, reply_markup=kb)


async def send_add_balance_prompt(target_msg, context: ContextTypes.DEFAULT_TYPE, edit: bool = False):
    min_d = get_setting_float("min_deposit", MIN_DEPOSIT)
    max_d = get_setting_float("max_deposit", MAX_DEPOSIT)
    context.user_data["awaiting"] = "deposit_amount"
    kb = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("₹10", callback_data="dep_amt:10"),
            InlineKeyboardButton("₹50", callback_data="dep_amt:50"),
            InlineKeyboardButton("₹100", callback_data="dep_amt:100"),
        ],
        [
            InlineKeyboardButton("₹500", callback_data="dep_amt:500"),
            InlineKeyboardButton("₹1000", callback_data="dep_amt:1000"),
        ],
        [
            InlineKeyboardButton("✍️ Custom Amount", callback_data="dep_custom"),
        ],
        [
            InlineKeyboardButton("🏠 𝗕𝗔𝗖𝗞 𝗧𝗢 𝗠𝗘𝗡𝗨", callback_data="nav:home"),
        ],
    ])
    txt = (
        "💳 <b>𝗔𝗗𝗗 𝗪𝗔𝗟𝗟𝗘𝗧 𝗕𝗔𝗟𝗔𝗡𝗖𝗘</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━━━\n"
        f"📉 <b>Min Deposit :</b> <code>{fmt_inr(min_d)}</code>\n"
        f"📈 <b>Max Deposit :</b> <code>{fmt_inr(max_d)}</code>\n\n"
        "Amount select karein ya type karke bhejein (<code>/cancel</code> se abort karein):"
    )
    if edit:
        await target_msg.edit_text(txt, parse_mode=ParseMode.HTML, reply_markup=kb)
    else:
        await target_msg.reply_text(txt, parse_mode=ParseMode.HTML, reply_markup=kb)


def build_upi_qr_bytes(upi_id: str, amount: float, note: str = ""):
    clean_upi = (upi_id or "").strip()
    amt_str = f"{float(amount):.2f}".rstrip("0").rstrip(".")
    params = {"pa": clean_upi, "am": amt_str, "cu": "INR"}
    if note:
        params["tn"] = note[:60]
    upi_uri = "upi://pay?" + urllib.parse.urlencode(params, quote_via=urllib.parse.quote)

    try:
        import qrcode
        qr = qrcode.QRCode(
            version=None,
            error_correction=qrcode.constants.ERROR_CORRECT_M,
            box_size=8,
            border=3,
        )
        qr.add_data(upi_uri)
        qr.make(fit=True)
        img = qr.make_image(fill_color="black", back_color="white")
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        buf.seek(0)
        buf.name = "upi_qr.png"
        return buf
    except Exception as e:
        logger.warning(f"Local QR generation fallback/error: {e}")

    try:
        import urllib.request as url_req
        encoded = urllib.parse.quote(upi_uri, safe="")
        url = f"https://api.qrserver.com/v1/create-qr-code/?size=320x320&data={encoded}"
        req = url_req.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with url_req.urlopen(req, timeout=3) as resp:
            data = resp.read()
            if data and len(data) > 100:
                buf = io.BytesIO(data)
                buf.name = "upi_qr.png"
                return buf
    except Exception as e:
        logger.warning(f"Remote QR fallback failed: {e}")

    return None


async def show_upi_payment_instructions(
    message_obj, context: ContextTypes.DEFAULT_TYPE, amount: float
):
    min_d = get_setting_float("min_deposit", MIN_DEPOSIT)
    max_d = get_setting_float("max_deposit", MAX_DEPOSIT)
    if amount < min_d or amount > max_d:
        await message_obj.reply_text(
            f"❌ Amount <b>{fmt_inr(min_d)}</b> se <b>{fmt_inr(max_d)}</b> ke beech hona chahiye.",
            parse_mode=ParseMode.HTML,
        )
        return

    upi_id = get_setting("upi_id", "ramsundarx@fam")
    qr_note = get_setting("qr_note", "Ramsundar Lodhi (ramsundarx@fam) QR / UPI ID par payment karke UTR aur Screenshot dono bhejein.")
    context.user_data["pending_deposit_amount"] = amount
    context.user_data.pop("pending_utr_code", None)
    context.user_data.pop("pending_utr_photo", None)
    context.user_data["awaiting"] = "submit_utr"

    caption_text = (
        f"🏦 <b>PhonePe / UPI QR Payment</b>\n\n"
        f"💵 Amount : <b>{fmt_inr(amount)}</b>\n"
        f"🆔 UPI ID : <code>{upi_id}</code>\n\n"
        f"ℹ️ {qr_note}\n\n"
        "<b>Step 1:</b> Payment karke apna <b>UTR</b> yahan bhejein.\n"
        "<b>Step 2:</b> Payment ka <b>Screenshot / Photo</b> bhejein.\n"
        "<i>(UTR + Photo dono milne ke baad hi Admin ko Approve/Reject request jayegi)</i>"
    )

    custom_qr_fid = get_setting("custom_qr_file_id", "").strip()
    if custom_qr_fid:
        try:
            await message_obj.reply_photo(
                photo=custom_qr_fid,
                caption=caption_text,
                parse_mode=ParseMode.HTML,
            )
            return
        except Exception as e:
            logger.warning(f"Failed to send custom QR photo ({custom_qr_fid}): {e}")

    fixed_qr_path = None
    for qf in FIXED_QR_FILES:
        if os.path.exists(qf) and os.path.getsize(qf) > 100:
            fixed_qr_path = qf
            break

    if fixed_qr_path:
        try:
            with open(fixed_qr_path, "rb") as qf_obj:
                await message_obj.reply_photo(
                    photo=qf_obj,
                    caption=caption_text,
                    parse_mode=ParseMode.HTML,
                )
            return
        except Exception as e:
            logger.warning(f"Failed to send fixed QR photo ({fixed_qr_path}): {e}")

    qr_buf = build_upi_qr_bytes(upi_id=upi_id, amount=amount, note=qr_note)
    if qr_buf is not None:
        try:
            await message_obj.reply_photo(
                photo=qr_buf,
                caption=caption_text,
                parse_mode=ParseMode.HTML,
            )
            return
        except Exception as e:
            logger.warning(f"Failed to send QR photo, falling back to text: {e}")

    await message_obj.reply_text(caption_text, parse_mode=ParseMode.HTML)


async def finalize_utr_approval_request(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    utr: str,
    amount: float,
    photo_file_id: str,
):
    dup = db_query("SELECT id, status FROM utr_payments WHERE utr = ?", (utr,), fetch="one")
    if dup:
        await update.message.reply_text("⚠️ Yeh UTR pehle hi submit ya use ho chuka hai.")
        return

    user = update.effective_user
    db_query(
        "INSERT INTO utr_payments (utr, user_id, amount, status, photo_file_id) VALUES (?, ?, ?, 'PENDING_ADMIN', ?)",
        (utr, user.id, amount, photo_file_id),
    )
    row = db_query("SELECT id FROM utr_payments WHERE utr = ?", (utr,), fetch="one")
    req_id = row[0] if row else 0

    await update.message.reply_text(
        f"⏳ <b>Payment Proof Submitted (UTR + Screenshot)</b>\n\n"
        f"🧾 Request ID : <code>#{req_id}</code>\n"
        f"💵 Amount : <b>{fmt_inr(amount)}</b>\n"
        f"🔢 UTR : <code>{utr}</code>\n"
        f"🖼️ Screenshot : <b>Attached</b>\n\n"
        "Admin/Owner ke Approve karne ke baad hi balance wallet mein add hoga.",
        parse_mode=ParseMode.HTML,
        reply_markup=back_home_keyboard(user.id),
    )

    kb = InlineKeyboardMarkup([
        [
            InlineKeyboardButton("✅ APPROVE", callback_data=f"utr_app:{req_id}"),
            InlineKeyboardButton("❌ REJECT", callback_data=f"utr_rej:{req_id}"),
        ]
    ])
    admin_msg = (
        f"💳 <b>New Deposit Approval Request #{req_id}</b>\n\n"
        f"👤 User : {user.first_name} (<code>{user.id}</code>)\n"
        f"💵 Amount : <b>{fmt_inr(amount)}</b>\n"
        f"🔢 UTR : <code>{utr}</code>\n"
        f"🖼️ Screenshot : <b>Attached</b>"
    )
    for aid in get_all_admin_ids():
        try:
            if photo_file_id:
                await context.bot.send_photo(
                    chat_id=aid,
                    photo=photo_file_id,
                    caption=admin_msg,
                    parse_mode=ParseMode.HTML,
                    reply_markup=kb,
                )
            else:
                await context.bot.send_message(
                    chat_id=aid, text=admin_msg, parse_mode=ParseMode.HTML, reply_markup=kb
                )
        except Exception as e:
            logger.warning(f"Failed to send UTR request to {aid}: {e}")


async def submit_utr_handler(
    update: Update, context: ContextTypes.DEFAULT_TYPE, utr_raw: str
):
    utr = re.sub(r"\s+", "", utr_raw)
    amount = context.user_data.get("pending_deposit_amount")

    if not amount:
        context.user_data.pop("awaiting", None)
        await update.message.reply_text("❌ Deposit amount session nahi mila. Dobara ADD BALANCE dabayein.")
        return

    if not re.fullmatch(r"[A-Za-z0-9]{8,24}", utr):
        await update.message.reply_text("❌ Valid UTR format bhejein (8-24 letters/digits) ya <code>/cancel</code> likhein:", parse_mode=ParseMode.HTML)
        return

    dup = db_query("SELECT id, status FROM utr_payments WHERE utr = ?", (utr,), fetch="one")
    if dup:
        await update.message.reply_text("⚠️ Yeh UTR pehle hi submit ya use ho chuka hai. Dusra UTR bhejein:")
        return

    pending_photo = context.user_data.pop("pending_utr_photo", None)
    if pending_photo:
        context.user_data.pop("pending_deposit_amount", None)
        context.user_data.pop("pending_utr_code", None)
        context.user_data.pop("awaiting", None)
        await finalize_utr_approval_request(update, context, utr, float(amount), pending_photo)
        return

    context.user_data["pending_utr_code"] = utr
    context.user_data["awaiting"] = "submit_utr_photo"
    await update.message.reply_text(
        f"✅ UTR <code>{utr}</code> note ho gaya.\n\n"
        "Ab payment ka <b>Screenshot / Photo</b> bhejein (<code>/cancel</code> se abort karein):",
        parse_mode=ParseMode.HTML,
    )


async def photo_message_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message:
        return
    if not await check_access_allowed(update):
        return

    user = update.effective_user
    awaiting = context.user_data.get("awaiting")

    if awaiting == "set_qr" and user and is_admin(user.id):
        photo_file_id = ""
        if update.message.photo:
            photo_file_id = update.message.photo[-1].file_id
        elif update.message.document and (update.message.document.mime_type or "").startswith("image/"):
            photo_file_id = update.message.document.file_id
        else:
            await update.message.reply_text("❌ Kripya QR code ki <b>Photo / Image</b> bhejein (ya <code>/cancel</code> likhein):", parse_mode=ParseMode.HTML)
            return

        set_setting("custom_qr_file_id", photo_file_id)
        context.user_data.pop("awaiting", None)
        await update.message.reply_photo(
            photo=photo_file_id,
            caption="✅ <b>QR Code Set Ho Gaya!</b>\n\nAb jab bhi koi user deposit karega, yahi QR bheja jayega.",
            parse_mode=ParseMode.HTML,
        )
        return

    await submit_utr_photo_handler(update, context)


async def submit_utr_photo_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message:
        return
    if not await check_access_allowed(update):
        return

    awaiting = context.user_data.get("awaiting")
    if awaiting not in ("submit_utr", "submit_utr_photo"):
        return

    amount = context.user_data.get("pending_deposit_amount")
    if not amount:
        context.user_data.pop("awaiting", None)
        context.user_data.pop("pending_utr_code", None)
        await update.message.reply_text("❌ Deposit session expire ho gaya. Dobara ADD BALANCE dabayein.")
        return

    photo_file_id = ""
    if update.message.photo:
        photo_file_id = update.message.photo[-1].file_id
    elif update.message.document and (update.message.document.mime_type or "").startswith("image/"):
        photo_file_id = update.message.document.file_id
    else:
        await update.message.reply_text("❌ Kripya payment ka <b>Photo / Screenshot</b> bhejein:", parse_mode=ParseMode.HTML)
        return

    utr = context.user_data.get("pending_utr_code")
    if not utr:
        context.user_data["pending_utr_photo"] = photo_file_id
        context.user_data["awaiting"] = "submit_utr"
        await update.message.reply_text(
            "✅ Screenshot mil gaya.\n\n"
            "Ab apna <b>UTR number</b> type karke bhejein (<code>/cancel</code> se abort karein):",
            parse_mode=ParseMode.HTML,
        )
        return

    context.user_data.pop("pending_deposit_amount", None)
    context.user_data.pop("pending_utr_code", None)
    context.user_data.pop("pending_utr_photo", None)
    context.user_data.pop("awaiting", None)
    await finalize_utr_approval_request(update, context, utr, float(amount), photo_file_id)


async def send_buy_account_menu(target_msg, edit: bool = False):
    cheap_cnt = db_query(
        "SELECT COUNT(*) FROM accounts_stock WHERE status = 'AVAILABLE' AND category = 'CHEAP'",
        fetch="one",
    )[0]
    good_cnt = db_query(
        "SELECT COUNT(*) FROM accounts_stock WHERE status = 'AVAILABLE' AND category = 'GOOD'",
        fetch="one",
    )[0]

    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton(f"🔥 Cheap Accounts ({cheap_cnt})", callback_data="buy_cat:CHEAP")],
        [InlineKeyboardButton(f"💎 Good Accounts ({good_cnt})", callback_data="buy_cat:GOOD")],
        [InlineKeyboardButton("🏠 𝗕𝗔𝗖𝗞 𝗧𝗢 𝗠𝗘𝗡𝗨", callback_data="nav:home")],
    ])
    txt = (
        "🛒 <b>𝗦𝗘𝗟𝗘𝗖𝗧 𝗔𝗖𝗖𝗢𝗨𝗡𝗧 𝗖𝗔𝗧𝗘𝗚𝗢𝗥𝗬</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━━━\n"
        "• <b>🔥 Cheap :</b> Low cost accounts\n"
        "• <b>💎 Good :</b> Clean / Fresh accounts"
    )
    if edit:
        await target_msg.edit_text(txt, parse_mode=ParseMode.HTML, reply_markup=kb)
    else:
        await target_msg.reply_text(txt, parse_mode=ParseMode.HTML, reply_markup=kb)


async def execute_account_purchase_by_id(
    query, context: ContextTypes.DEFAULT_TYPE, stk_id: int
):
    uid = query.from_user.id
    conn = sqlite3.connect(DB_PATH, timeout=30.0)
    cur = conn.cursor()
    cur.execute("PRAGMA busy_timeout=30000;")
    try:
        cur.execute("BEGIN IMMEDIATE;")
        cur.execute(
            "SELECT id, country, category, price, phone, two_fa_password, session_string, api_id, api_hash "
            "FROM accounts_stock WHERE id = ? AND status = 'AVAILABLE'",
            (stk_id,),
        )
        row = cur.fetchone()
        if not row:
            conn.rollback()
            await query.message.reply_text("❌ Yeh account pehle hi kisi ne kharid liya ya stock se hat gaya hai.")
            return

        _, ctry, cat, price, phone, two_fa_pw, sess_str, a_id, a_hash = row
        unit_price = float(price)

        cur.execute("SELECT balance FROM users WHERE user_id = ?", (uid,))
        bal_row = cur.fetchone()
        curr_bal = float(bal_row[0]) if bal_row else 0.0
        if curr_bal < unit_price:
            conn.rollback()
            await query.message.reply_text(
                f"❌ <b>Insufficient Balance!</b>\n\n"
                f"Account Price : <b>{fmt_inr(unit_price)}</b>\n"
                f"Your Wallet : <b>{fmt_inr(curr_bal)}</b>",
                parse_mode=ParseMode.HTML,
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("💳 𝗔𝗗𝗗 𝗕𝗔𝗟𝗔𝗡𝗖𝗘", callback_data="nav:add_bal")],
                    [InlineKeyboardButton("🏠 𝗕𝗔𝗖𝗞 𝗧𝗢 𝗠𝗘𝗡𝗨", callback_data="nav:home")],
                ]),
            )
            return

        cur.execute(
            "UPDATE users SET balance = ROUND(balance - ?, 2) WHERE user_id = ?",
            (unit_price, uid),
        )
        cur.execute(
            "INSERT INTO orders "
            "(user_id, country, category, price, phone, two_fa_password, session_string, api_id, api_hash, status) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'ACTIVE')",
            (uid, ctry, cat, unit_price, phone, two_fa_pw or "", sess_str or "", a_id or 0, a_hash or ""),
        )
        order_id = cur.lastrowid
        cur.execute("DELETE FROM accounts_stock WHERE id = ?", (stk_id,))

        cur.execute("SELECT balance FROM users WHERE user_id = ?", (uid,))
        new_bal_row = cur.fetchone()
        new_bal = float(new_bal_row[0]) if new_bal_row else 0.0
        conn.commit()
    except Exception as e:
        conn.rollback()
        await query.message.reply_text(f"❌ Purchase error: {e}")
        return
    finally:
        conn.close()

    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("🔐 Get OTP", callback_data=f"get_otp:{order_id}")],
        [InlineKeyboardButton("🏠 𝗕𝗔𝗖𝗞 𝗧𝗢 𝗠𝗘𝗡𝗨", callback_data="nav:home")],
    ])
    await query.message.reply_text(
        f"✅ <b>Account Purchased!</b>\n\n"
        f"🧾 Order : <code>#{order_id}</code>\n"
        f"🌍 Country : <b>{ctry}</b>\n"
        f"🏷️ Category : <b>{cat}</b>\n"
        f"💸 Paid : <b>{fmt_inr(unit_price)}</b>\n"
        f"💰 Wallet Left : <b>{fmt_inr(new_bal)}</b>\n\n"
        f"📞 Number : <code>{phone}</code>",
        parse_mode=ParseMode.HTML,
        reply_markup=kb,
    )
    await send_log_event(
        context,
        "🛒 NEW PURCHASE SUCCESSFUL",
        [
            f"🆔 <b>User Chat ID:</b> <code>{uid}</code>",
            f"🧾 <b>Order ID:</b> <code>#{order_id}</code>",
            f"🌍 <b>Country / Cat:</b> <b>{ctry}</b> ({cat})",
            f"📞 <b>Number:</b> <code>{phone}</code>",
            f"💸 <b>Amount Paid:</b> <code>{fmt_inr(unit_price)}</code>",
        ],
    )


async def deliver_live_otp_only(query, order_id: int, user_id: int):
    row = db_query(
        "SELECT phone, otp, two_fa_password, session_string, api_id, api_hash "
        "FROM orders WHERE id = ? AND user_id = ?",
        (order_id, user_id),
        fetch="one",
    )
    if not row:
        await query.message.reply_text("❌ Order nahi mila.")
        return

    phone, cur_otp, pw, sess_str, a_id, a_hash = row
    live_code = await fetch_live_5digit_otp(
        order_id, phone, cur_otp or "", sess_str or "", a_id or 0, a_hash or ""
    )

    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("🔄 Refresh OTP", callback_data=f"get_otp:{order_id}")],
        [InlineKeyboardButton("🏠 𝗕𝗔𝗖𝗞 𝗧𝗢 𝗠𝗘𝗡𝗨", callback_data="nav:home")],
    ])

    if not live_code:
        await query.message.reply_text(
            "⏳ <b>Abhi koi naya 5-digit OTP nahi mila.</b>\n"
            "Pehle app/device mein number daal kar OTP bhejein, phir <b>Refresh OTP</b> dabayein.",
            parse_mode=ParseMode.HTML,
            reply_markup=kb,
        )
        return

    await query.message.reply_text(
        f"🔐 <b>Live OTP</b>\n\n"
        f"📞 Number : <code>{phone}</code>\n"
        f"🔢 OTP : <code>{live_code}</code>",
        parse_mode=ParseMode.HTML,
        reply_markup=kb,
    )

    if pw and str(pw).strip():
        await query.message.reply_text(
            f"🔑 <b>2-Step Password</b>\n🔒 Password : <code>{pw.strip()}</code>",
            parse_mode=ParseMode.HTML,
        )


async def send_my_accounts(target_msg, user_id: int, edit: bool = False):
    rows = db_query(
        "SELECT id, country, category, phone, otp, created_at "
        "FROM orders WHERE user_id = ? ORDER BY id DESC LIMIT 10",
        (user_id,),
        fetch="all",
    )
    if not rows:
        txt = "📦 <b>𝗠𝗬 𝗔𝗖𝗖𝗢𝗨𝗡𝗧𝗦</b>\n\nAapne abhi tak koi account nahi kharida hai."
        kb = back_home_keyboard(user_id)
        if edit:
            await target_msg.edit_text(txt, parse_mode=ParseMode.HTML, reply_markup=kb)
        else:
            await target_msg.reply_text(txt, parse_mode=ParseMode.HTML, reply_markup=kb)
        return

    if edit:
        await target_msg.edit_text(
            f"📦 <b>𝗠𝗬 𝗔𝗖𝗖𝗢𝗨𝗡𝗧𝗦 (Last {len(rows)})</b>\nNeeche har account ka OTP button diya gaya hai:",
            parse_mode=ParseMode.HTML,
            reply_markup=back_home_keyboard(user_id),
        )

    for oid, ctry, cat, phone, otp, dt in rows:
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔐 Get OTP", callback_data=f"get_otp:{oid}")]
        ])
        otp_txt = f"\n🔢 Last OTP : <code>{otp}</code>" if otp else ""
        await target_msg.reply_text(
            f"📱 <b>Order #{oid}</b> ({ctry} | {cat})\n"
            f"📞 Number : <code>{phone}</code>{otp_txt}\n"
            f"🕒 {dt}",
            parse_mode=ParseMode.HTML,
            reply_markup=kb,
        )


async def process_awaited_input(
    update: Update, context: ContextTypes.DEFAULT_TYPE, text: str, user
) -> bool:
    awaiting = context.user_data.get("awaiting")
    if not awaiting:
        return False

    if text.lower() == "/cancel":
        await cleanup_login_client(context)
        context.user_data.pop("awaiting", None)
        context.user_data.pop("login_draft", None)
        context.user_data.pop("login_cat", None)
        context.user_data.pop("pending_deposit_amount", None)
        context.user_data.pop("pending_utr_code", None)
        context.user_data.pop("pending_utr_photo", None)
        dash_txt, dash_kb = build_home_dashboard(user.id, user.first_name or "User")
        await update.message.reply_text(
            "❌ <b>Cancelled.</b>\n\n" + dash_txt,
            parse_mode=ParseMode.HTML,
            reply_markup=dash_kb,
        )
        return True

    if awaiting == "deposit_amount":
        try:
            amt = float(text)
        except ValueError:
            await update.message.reply_text("❌ Sahi number mein amount bhejein (jaise 50).")
            return True
        context.user_data.pop("awaiting", None)
        await show_upi_payment_instructions(update.message, context, amt)
        return True

    if awaiting == "submit_utr":
        await submit_utr_handler(update, context, text)
        return True

    if awaiting == "submit_utr_photo":
        await update.message.reply_text(
            f"🔢 UTR <code>{context.user_data.get('pending_utr_code', '')}</code> ke saath payment ka <b>Photo / Screenshot</b> bhejein (ya <code>/cancel</code> likhein):",
            parse_mode=ParseMode.HTML,
        )
        return True

    if not is_admin(user.id):
        context.user_data.pop("awaiting", None)
        return True

    if awaiting == "set_qr":
        await update.message.reply_text(
            "🖼️ Kripya QR code ki <b>Photo / Image</b> bhejein (ya <code>/cancel</code> likhein):",
            parse_mode=ParseMode.HTML,
        )
        return True

    if awaiting == "login_phone":
        phone = re.sub(r"\s+", "", text)
        if not re.fullmatch(r"\+?\d{7,15}", phone):
            await update.message.reply_text(
                "❌ Sahi phone number bhejein (jaise <code>+919876543210</code>):",
                parse_mode=ParseMode.HTML,
            )
            return True
        if not phone.startswith("+"):
            phone = "+" + phone

        country = detect_country_from_phone(phone)
        cat = context.user_data.get("login_cat", "CHEAP")
        ok, info = await start_telethon_login_otp(
            context, phone, DEFAULT_API_ID, DEFAULT_API_HASH
        )
        if not ok:
            await update.message.reply_text(f"❌ Login start failed: {info}")
            context.user_data.pop("awaiting", None)
            return True

        context.user_data["login_draft"] = {
            "phone": phone,
            "country": country,
            "category": cat,
            "api_id": DEFAULT_API_ID,
            "api_hash": DEFAULT_API_HASH,
            "two_fa": "",
            "session_string": "",
        }
        context.user_data["awaiting"] = "login_otp"
        await update.message.reply_text(
            f"🌍 Country Auto-Detected: <b>{country}</b> ({cat})\n"
            f"📲 <code>{phone}</code> — {info}.\n\n"
            "OTP bhejein:",
            parse_mode=ParseMode.HTML,
        )
        return True

    if awaiting == "login_otp":
        status, payload = await complete_telethon_login_otp(context, text.strip())
        if status == "NEED_2FA":
            context.user_data["awaiting"] = "login_2fa"
            await update.message.reply_text(
                "🔐 Is account par 2FA password laga hai. Password bhejein:"
            )
            return True
        if status == "ERROR":
            context.user_data.pop("awaiting", None)
            context.user_data.pop("login_draft", None)
            await update.message.reply_text(f"❌ Login error: {payload}")
            return True

        draft = context.user_data.get("login_draft", {})
        draft["session_string"] = payload
        context.user_data["login_draft"] = draft
        context.user_data["awaiting"] = "login_price"
        await update.message.reply_text(
            f"✅ Login Successful: <code>{draft.get('phone')}</code> (<b>{draft.get('country')}</b>)\n\n"
            "Is account ka price (₹) kitna rakhna hai? (jaise <code>25</code> ya <code>60</code>):",
            parse_mode=ParseMode.HTML,
        )
        return True

    if awaiting == "login_2fa":
        pw = text.strip()
        status, payload = await complete_telethon_login_2fa(context, pw)
        if status == "ERROR":
            context.user_data.pop("awaiting", None)
            context.user_data.pop("login_draft", None)
            await update.message.reply_text(f"❌ 2FA login failed: {payload}")
            return True

        draft = context.user_data.get("login_draft", {})
        draft["two_fa"] = pw
        draft["session_string"] = payload
        context.user_data["login_draft"] = draft
        context.user_data["awaiting"] = "login_price"
        await update.message.reply_text(
            f"✅ 2FA Login Successful: <code>{draft.get('phone')}</code> (<b>{draft.get('country')}</b>)\n\n"
            "Is account ka price (₹) kitna rakhna hai? (jaise <code>25</code> ya <code>60</code>):",
            parse_mode=ParseMode.HTML,
        )
        return True

    if awaiting == "paste_session_phone":
        phone = re.sub(r"\s+", "", text)
        if not re.fullmatch(r"\+?\d{7,15}", phone):
            await update.message.reply_text(
                "❌ Sahi phone number bhejein (jaise <code>+919876543210</code>):",
                parse_mode=ParseMode.HTML,
            )
            return True
        if not phone.startswith("+"):
            phone = "+" + phone
        draft = context.user_data.get("login_draft", {})
        draft["phone"] = phone
        draft["country"] = detect_country_from_phone(phone)
        context.user_data["login_draft"] = draft
        context.user_data["awaiting"] = "paste_session_str"
        await update.message.reply_text(
            f"🌍 Country: <b>{draft['country']}</b>\n"
            "Step 2/4: Ab Telethon <b>StringSession</b> paste karein:",
            parse_mode=ParseMode.HTML,
        )
        return True

    if awaiting == "paste_session_str":
        sess_str = text.strip()
        draft = context.user_data.get("login_draft", {})
        a_id = draft.get("api_id", DEFAULT_API_ID)
        a_hash = draft.get("api_hash", DEFAULT_API_HASH)
        ok, reason, _ = await validate_and_connect_session(sess_str, a_id, a_hash)
        if not ok:
            await update.message.reply_text(
                f"❌ <b>Invalid Session:</b> {reason}\n\n"
                "Sahi StringSession bhejein ya <code>/cancel</code> likhein:",
                parse_mode=ParseMode.HTML,
            )
            return True
        draft["session_string"] = sess_str
        context.user_data["login_draft"] = draft
        context.user_data["awaiting"] = "paste_session_2fa"
        await update.message.reply_text(
            "✅ Session valid hai!\n"
            "Step 3/4: Agar account par 2FA password laga hai to bhejein, warna <code>skip</code> likhein:",
            parse_mode=ParseMode.HTML,
        )
        return True

    if awaiting == "paste_session_2fa":
        pw = "" if text.strip().lower() in ("skip", "-", "no", "none") else text.strip()
        draft = context.user_data.get("login_draft", {})
        draft["two_fa"] = pw
        context.user_data["login_draft"] = draft
        context.user_data["awaiting"] = "login_price"
        await update.message.reply_text(
            "Step 4/4: Is account ka price (₹) likhein (jaise <code>30</code>):",
            parse_mode=ParseMode.HTML,
        )
        return True

    if awaiting == "login_price":
        try:
            price = float(text.strip())
            if price <= 0:
                raise ValueError()
        except ValueError:
            await update.message.reply_text("❌ Sahi price (₹) likhein, jaise <code>25</code> ya <code>60</code>:", parse_mode=ParseMode.HTML)
            return True

        draft = context.user_data.pop("login_draft", {})
        context.user_data.pop("login_cat", None)
        context.user_data.pop("awaiting", None)
        phone = draft.get("phone", "")
        country = draft.get("country", "Unknown")
        cat = draft.get("category", "CHEAP")
        sess_str = draft.get("session_string", "")
        two_fa = draft.get("two_fa", "")

        db_query(
            "INSERT OR REPLACE INTO accounts_stock "
            "(country, category, price, phone, two_fa_password, session_string, api_id, api_hash, status) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'AVAILABLE')",
            (
                country,
                cat,
                price,
                phone,
                two_fa,
                sess_str,
                draft.get("api_id", DEFAULT_API_ID),
                draft.get("api_hash", DEFAULT_API_HASH),
            ),
        )
        await update.message.reply_text(
            f"✅ <b>Account Added To Stock!</b>\n\n"
            f"📞 Number : <code>{phone}</code>\n"
            f"🌍 Country : <b>{country}</b>\n"
            f"🏷️ Category : <b>{cat}</b>\n"
            f"💰 Price : <b>{fmt_inr(price)}</b>",
            parse_mode=ParseMode.HTML,
        )
        return True

    return False


async def process_admin_command_input(
    update: Update, context: ContextTypes.DEFAULT_TYPE, text: str, user
) -> bool:
    awaiting = context.user_data.get("awaiting")
    if not awaiting or not is_admin(user.id):
        return False

    handled = True
    context.user_data.pop("awaiting", None)

    if awaiting == "ban_user" and text.isdigit():
        target_id = int(text)
        if target_id == OWNER_ID:
            await update.message.reply_text("⚠️ Owner ko ban nahi kiya ja sakta.")
        else:
            db_query(
                "INSERT INTO users (user_id, username, first_name, balance, is_banned) VALUES (?, '', 'User', 0.0, 1) "
                "ON CONFLICT(user_id) DO UPDATE SET is_banned = 1",
                (target_id,),
            )
            await update.message.reply_text(f"🚫 User <code>{target_id}</code> ban kar diya gaya hai.", parse_mode=ParseMode.HTML)
    elif awaiting == "unban_user" and text.isdigit():
        target_id = int(text)
        db_query("UPDATE users SET is_banned = 0 WHERE user_id = ?", (target_id,))
        await update.message.reply_text(f"✅ User <code>{target_id}</code> unban kar diya gaya hai.", parse_mode=ParseMode.HTML)
    elif awaiting == "set_ref":
        set_setting("referral_amount", str(float(text)))
        await update.message.reply_text(f"✅ Referral reward updated: <b>{fmt_inr(float(text))}</b>", parse_mode=ParseMode.HTML)
    elif awaiting == "set_upi":
        parts = [p.strip() for p in text.split("|", 1)]
        set_setting("upi_id", parts[0])
        if len(parts) > 1 and parts[1]:
            set_setting("qr_note", parts[1])
        await update.message.reply_text("✅ UPI / QR settings updated.")
    elif awaiting == "add_bal":
        uid_s, amt_s = [p.strip() for p in text.split("|", 1)]
        amt = float(amt_s)
        db_query("UPDATE users SET balance = ROUND(balance + ?, 2) WHERE user_id = ?", (amt, int(uid_s)))
        await update.message.reply_text(f"✅ Added {fmt_inr(amt)} to user <code>{uid_s}</code>.", parse_mode=ParseMode.HTML)
    elif awaiting == "ded_bal":
        uid_s, amt_s = [p.strip() for p in text.split("|", 1)]
        amt = float(amt_s)
        db_query(
            "UPDATE users SET balance = CASE WHEN balance - ? < 0 THEN 0 ELSE ROUND(balance - ?, 2) END WHERE user_id = ?",
            (amt, amt, int(uid_s)),
        )
        await update.message.reply_text(f"✅ Deducted {fmt_inr(amt)} from user <code>{uid_s}</code>.", parse_mode=ParseMode.HTML)
    elif awaiting == "add_ch":
        parts = [p.strip() for p in text.split("|")]
        cid = parts[0]
        title = parts[1] if len(parts) > 1 and parts[1] else "Channel"
        link = parts[2] if len(parts) > 2 else ""
        default_req = context.user_data.pop("add_ch_mode", 0)
        is_req = 1 if (len(parts) > 3 and parts[3] == "1") else (0 if (len(parts) > 3 and parts[3] == "0") else default_req)
        if link.upper() == "AUTO" or not link:
            try:
                target_cid = int(cid) if cid.lstrip("-").isdigit() else cid
                inv = await context.bot.create_chat_invite_link(
                    chat_id=target_cid, creates_join_request=bool(is_req)
                )
                link = inv.invite_link
            except Exception as e:
                logger.warning(f"Invite link creation failed for {cid}: {e}")
        db_query(
            "INSERT OR REPLACE INTO channels (chat_id, title, invite_link, is_request_only) VALUES (?, ?, ?, ?)",
            (cid, title, link.strip(), is_req),
        )
        mode_lbl = "📩 Request-Only Channel" if is_req == 1 else "⚡ Instant Join Channel"
        await update.message.reply_text(
            f"✅ <b>Channel Added!</b>\n\n"
            f"📢 Title : <b>{title}</b>\n"
            f"🆔 Chat ID : <code>{cid}</code>\n"
            f"⚙️ Type : <b>{mode_lbl}</b>",
            parse_mode=ParseMode.HTML,
        )
    elif awaiting == "add_admin" and text.isdigit():
        db_query("INSERT OR IGNORE INTO admins (user_id) VALUES (?)", (int(text),))
        await update.message.reply_text(f"👑 Admin Added: <code>{text}</code>", parse_mode=ParseMode.HTML)
    elif awaiting == "rem_admin" and text.isdigit():
        if int(text) == OWNER_ID:
            await update.message.reply_text("⚠️ Owner ko remove nahi kiya ja sakta.")
        else:
            db_query("DELETE FROM admins WHERE user_id = ?", (int(text),))
            await update.message.reply_text(f"🚫 Admin Removed: <code>{text}</code>", parse_mode=ParseMode.HTML)
    else:
        handled = False

    return handled


async def send_channel_remove_list(message_obj, edit: bool = False):
    rows = db_query("SELECT chat_id, title, is_request_only FROM channels", fetch="all")
    kb_rows = []
    for cid, title, req_only in rows:
        tag = "📩 Request" if req_only else "⚡ Instant"
        kb_rows.append([
            InlineKeyboardButton(f"📢 {title} [{tag}]", callback_data="noop"),
            InlineKeyboardButton("🗑️", callback_data=f"del_ch:{cid}"),
        ])
    kb_rows.append([InlineKeyboardButton("⬅️ Back", callback_data="adm_back")])

    txt = (
        "🗑️ <b>Remove Channel</b>\n\nKisi channel ko hatane ke liye uske saamne 🗑️ dabayein:"
        if rows
        else "🗑️ <b>Remove Channel</b>\n\nKoi channel added nahi hai."
    )
    markup = InlineKeyboardMarkup(kb_rows)
    if edit:
        await message_obj.edit_text(txt, parse_mode=ParseMode.HTML, reply_markup=markup)
    else:
        await message_obj.reply_text(txt, parse_mode=ParseMode.HTML, reply_markup=markup)


async def send_stock_overview(message_obj):
    rows = db_query(
        "SELECT id, country, category, price, phone FROM accounts_stock WHERE status = 'AVAILABLE' ORDER BY id ASC",
        fetch="all",
    )
    if not rows:
        await message_obj.reply_text("📦 Stock abhi khali hai (0 accounts).")
        return

    lines = [f"📦 <b>Available Stock ({len(rows)})</b>\n"]
    kb_rows = []
    for sid, ctry, cat, price, phone in rows[:15]:
        lines.append(f"• <code>{phone}</code> | {ctry} | {cat} | {fmt_inr(float(price))}")
        kb_rows.append([InlineKeyboardButton(f"🗑️ Del {phone}", callback_data=f"del_stk:{sid}")])
    kb_rows.append([InlineKeyboardButton("⬅️ Back", callback_data="adm_back")])

    await message_obj.reply_text(
        "\n".join(lines), parse_mode=ParseMode.HTML, reply_markup=InlineKeyboardMarkup(kb_rows)
    )


async def handle_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await check_access_allowed(update):
        return

    query = update.callback_query
    await query.answer()
    data = query.data
    user = query.from_user

    if data == "noop":
        return

    if data == "check_join":
        if await check_force_join(update, context):
            text, markup = build_home_dashboard(user.id, user.first_name or "User")
            await query.message.edit_text(
                "✅ <b>Verified!</b>\n\n" + text,
                parse_mode=ParseMode.HTML,
                reply_markup=markup,
            )
        return

    if data.startswith("nav:"):
        dest = data.split(":", 1)[1]
        if dest != "support" and not await check_force_join(update, context):
            return

        if dest == "home":
            text, markup = build_home_dashboard(user.id, user.first_name or "User")
            await query.message.edit_text(text, parse_mode=ParseMode.HTML, reply_markup=markup)
            return
        if dest == "buy":
            await send_buy_account_menu(query.message, edit=True)
            return
        if dest == "add_bal":
            await send_add_balance_prompt(query.message, context, edit=True)
            return
        if dest == "wallet":
            await send_my_wallet(query.message, user.id, edit=True)
            return
        if dest == "accounts":
            await send_my_accounts(query.message, user.id, edit=True)
            return
        if dest == "refer":
            await send_refer_earn(query.message, context, user.id, edit=True)
            return
        if dest == "support":
            await send_support(query.message, user.id, edit=True)
            return
        if dest == "admin":
            if not is_admin(user.id):
                await query.message.reply_text("🚫 Admin only.")
                return
            await query.message.edit_text(
                "🛠️ <b>Admin Control Panel</b>",
                parse_mode=ParseMode.HTML,
                reply_markup=admin_panel_keyboard(),
            )
            return

    if data == "dep_custom":
        min_d = get_setting_float("min_deposit", MIN_DEPOSIT)
        max_d = get_setting_float("max_deposit", MAX_DEPOSIT)
        context.user_data["awaiting"] = "deposit_amount"
        context.user_data.pop("pending_deposit_amount", None)
        context.user_data.pop("pending_utr_code", None)
        context.user_data.pop("pending_utr_photo", None)
        await query.message.reply_text(
            f"✍️ <b>Custom Deposit Amount</b>\n\n"
            f"Min : <b>{fmt_inr(min_d)}</b> | Max : <b>{fmt_inr(max_d)}</b>\n"
            "Kitna amount deposit karna hai, yahan type karke bhejein (jaise <code>25</code> ya <code>75</code>):",
            parse_mode=ParseMode.HTML,
        )
        return

    if data.startswith("dep_amt:"):
        amt = float(data.split(":")[1])
        context.user_data.pop("awaiting", None)
        await show_upi_payment_instructions(query.message, context, amt)
        return

    if data.startswith("buy_cat:"):
        if not await check_force_join(update, context):
            return
        cat = data.split(":")[1]
        countries = db_query(
            "SELECT country, COUNT(*) FROM accounts_stock WHERE status = 'AVAILABLE' AND category = ? GROUP BY country",
            (cat,),
            fetch="all",
        )
        if not countries:
            await query.message.edit_text(
                f"❌ {cat} category mein abhi stock nahi hai.",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("⬅️ Back", callback_data="nav:buy")]
                ]),
            )
            return
        kb_rows = [
            [InlineKeyboardButton(f"🌍 {ctry} ({cnt})", callback_data=f"buy_ctry:{cat}:{ctry}")]
            for ctry, cnt in countries
        ]
        kb_rows.append([InlineKeyboardButton("⬅️ Back", callback_data="nav:buy")])
        await query.message.edit_text(
            f"🌍 <b>Select Country ({cat})</b>",
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup(kb_rows),
        )
        return

    if data.startswith("buy_ctry:"):
        if not await check_force_join(update, context):
            return
        _, cat, ctry = data.split(":", 2)
        items = db_query(
            "SELECT id, phone, price FROM accounts_stock "
            "WHERE status = 'AVAILABLE' AND category = ? AND country = ? ORDER BY id ASC",
            (cat, ctry),
            fetch="all",
        )
        if not items:
            await query.message.edit_text(
                "❌ Is country & category mein abhi stock nahi hai.",
                reply_markup=InlineKeyboardMarkup([
                    [InlineKeyboardButton("⬅️ Back", callback_data=f"buy_cat:{cat}")]
                ]),
            )
            return

        kb_rows = [
            [
                InlineKeyboardButton(
                    f"📞 {phone} — {fmt_inr(float(pr))}",
                    callback_data=f"buy_stk:{sid}",
                )
            ]
            for sid, phone, pr in items
        ]
        kb_rows.append([InlineKeyboardButton("⬅️ Back", callback_data=f"buy_cat:{cat}")])
        await query.message.edit_text(
            f"🌍 <b>{ctry} ({cat}) — Select Account & Price</b>",
            parse_mode=ParseMode.HTML,
            reply_markup=InlineKeyboardMarkup(kb_rows),
        )
        return

    if data.startswith("buy_stk:"):
        if not await check_force_join(update, context):
            return
        sid_s = data.split(":")[1]
        if sid_s.isdigit():
            await execute_account_purchase_by_id(query, context, int(sid_s))
        return

    if data.startswith("get_otp:"):
        oid_s = data.split(":")[1]
        if oid_s.isdigit():
            await deliver_live_otp_only(query, int(oid_s), user.id)
        return

    if data.startswith("utr_app:") or data.startswith("utr_rej:"):
        if not is_admin(user.id):
            await query.message.reply_text("🚫 Admin only.")
            return
        action, req_s = data.split(":")
        req_id = int(req_s)
        rec = db_query(
            "SELECT user_id, amount, utr, status FROM utr_payments WHERE id = ?",
            (req_id,),
            fetch="one",
        )
        if not rec or rec[3] != "PENDING_ADMIN":
            await query.message.edit_text("ℹ️ Yeh request pehle hi process ho chuki hai.")
            return

        target_uid, amt, utr, _ = rec
        if action == "utr_app":
            db_query("UPDATE utr_payments SET status = 'APPROVED' WHERE id = ?", (req_id,))
            db_query(
                "UPDATE users SET balance = ROUND(balance + ?, 2) WHERE user_id = ?",
                (float(amt), target_uid),
            )
            res_txt = f"✅ Approved #{req_id} | {fmt_inr(float(amt))} credited to <code>{target_uid}</code>"
            if query.message.photo:
                await query.message.edit_caption(caption=res_txt, parse_mode=ParseMode.HTML)
            else:
                await query.message.edit_text(res_txt, parse_mode=ParseMode.HTML)
            try:
                await context.bot.send_message(
                    chat_id=target_uid,
                    text=f"✅ <b>Deposit Approved!</b>\n💵 {fmt_inr(float(amt))} aapke wallet mein add ho gaye hain.",
                    parse_mode=ParseMode.HTML,
                )
            except Exception:
                pass
            await send_log_event(
                context,
                "✅ NEW DEPOSIT SUCCESSFUL",
                [
                    f"🆔 <b>User Chat ID:</b> <code>{target_uid}</code>",
                    f"💵 <b>Amount:</b> <code>{fmt_inr(float(amt))}</code>",
                    f"🧾 <b>UTR:</b> <code>{utr}</code>",
                ],
            )
        else:
            db_query("UPDATE utr_payments SET status = 'REJECTED' WHERE id = ?", (req_id,))
            rej_txt = f"❌ Rejected UTR #{req_id}."
            if query.message.photo:
                await query.message.edit_caption(caption=rej_txt, parse_mode=ParseMode.HTML)
            else:
                await query.message.edit_text(rej_txt, parse_mode=ParseMode.HTML)
            try:
                await context.bot.send_message(
                    chat_id=target_uid,
                    text=f"❌ <b>Deposit Rejected</b>\nUTR <code>{utr}</code> verify nahi ho saka.",
                    parse_mode=ParseMode.HTML,
                )
            except Exception:
                pass
        return

    if not is_admin(user.id):
        await query.message.reply_text("🚫 Admin only.")
        return

    if data == "adm_toggle_maint":
        new_val = "0" if is_maintenance_on() else "1"
        set_setting("maintenance_mode", new_val)
        await query.message.edit_text(
            "🛠️ <b>Admin Control Panel</b>",
            parse_mode=ParseMode.HTML,
            reply_markup=admin_panel_keyboard(),
        )
        return

    if data == "adm_back":
        await query.message.edit_text(
            "🛠️ <b>Admin Control Panel</b>",
            parse_mode=ParseMode.HTML,
            reply_markup=admin_panel_keyboard(),
        )
        return

    if data == "adm_total_users":
        total_row = db_query("SELECT COUNT(*) FROM users", fetch="one")
        total_users = total_row[0] if total_row else 0

        ver_row = db_query("SELECT COUNT(*) FROM users WHERE is_verified = 1", fetch="one")
        verified_users = ver_row[0] if ver_row else 0

        unverified_users = max(0, total_users - verified_users)

        ban_row = db_query("SELECT COUNT(*) FROM users WHERE is_banned = 1", fetch="one")
        banned_users = ban_row[0] if ban_row else 0

        stats_txt = (
            "👥 <b>𝗧𝗢𝗧𝗔𝗟 𝗨𝗦𝗘𝗥𝗦 𝗦𝗧𝗔𝗧𝗦</b>\n"
            "━━━━━━━━━━━━━━━━━━━━━━━━\n"
            f"📊 <b>Total Users :</b> <code>{total_users}</code>\n"
            f"✅ <b>Verified Users :</b> <code>{verified_users}</code>\n"
            f"❌ <b>Unverified Users :</b> <code>{unverified_users}</code>\n"
            f"🚫 <b>Banned Users :</b> <code>{banned_users}</code>\n"
            "━━━━━━━━━━━━━━━━━━━━━━━━"
        )
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("🔄 Refresh", callback_data="adm_total_users")],
            [InlineKeyboardButton("⬅️ Back to Admin Panel", callback_data="adm_back")],
        ])
        await query.message.edit_text(
            stats_txt,
            parse_mode=ParseMode.HTML,
            reply_markup=kb,
        )
        return

    if data == "adm_add_ch":
        kb = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("⚡ Instant Join Channel", callback_data="add_ch_type:0"),
                InlineKeyboardButton("📩 Request-Only Channel", callback_data="add_ch_type:1"),
            ],
            [InlineKeyboardButton("⬅️ Back", callback_data="adm_back")],
        ])
        await query.message.edit_text(
            "➕ <b>Add Force-Join Channel</b>\n\n"
            "• <b>⚡ Instant Join :</b> Public ya Private channel jisme direct join hota hai (leave karne par turant pakda jayega).\n"
            "• <b>📩 Request-Only :</b> Private channel jisme sirf <b>Pending Join Request</b> wale users verified maane jayenge.\n\n"
            "Channel type chunein:",
            parse_mode=ParseMode.HTML,
            reply_markup=kb,
        )
        return

    if data.startswith("add_ch_type:"):
        mode_val = int(data.split(":")[1])
        context.user_data["add_ch_mode"] = mode_val
        context.user_data["awaiting"] = "add_ch"
        type_name = "📩 Request-Only Channel" if mode_val == 1 else "⚡ Instant Join Channel"
        await query.message.reply_text(
            f"➕ <b>{type_name}</b>\n\n"
            "Is format mein bhejein (Bot ko channel mein <b>Admin</b> zaroor banayein):\n"
            "<code>CHAT_ID | Channel Name | AUTO</code>\n\n"
            "Ya custom invite link ke saath:\n"
            "<code>-1001234567890 | VIP Channel | https://t.me/+xxxx</code>",
            parse_mode=ParseMode.HTML,
        )
        return

    if data == "adm_set_qr":
        context.user_data["awaiting"] = "set_qr"
        await query.message.reply_text(
            "🖼️ <b>Set Payment QR</b>\n\n"
            "Apne QR code ki <b>Photo / Screenshot</b> yahan bhejein (<code>/cancel</code> se abort karein):",
            parse_mode=ParseMode.HTML,
        )
        return

    if data == "adm_rem_qr":
        set_setting("custom_qr_file_id", "")
        removed_local = False
        for qf in FIXED_QR_FILES:
            if os.path.exists(qf):
                try:
                    os.remove(qf)
                    removed_local = True
                except Exception:
                    pass
        msg = "🗑️ <b>Custom QR Remove Kar Diya Gaya Hai!</b>"
        if removed_local:
            msg += " (Local QR file bhi hata di gayi hai)"
        await query.message.reply_text(msg, parse_mode=ParseMode.HTML)
        return

    if data == "adm_login_start":
        kb = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("🔥 CHEAP Account", callback_data="login_cat:CHEAP"),
                InlineKeyboardButton("💎 GOOD Account", callback_data="login_cat:GOOD"),
            ],
            [InlineKeyboardButton("⬅️ Back", callback_data="adm_back")],
        ])
        await query.message.edit_text(
            "📱 <b>Select Category For New Account</b>",
            parse_mode=ParseMode.HTML,
            reply_markup=kb,
        )
        return

    if data.startswith("login_cat:"):
        cat = data.split(":")[1]
        context.user_data["login_cat"] = cat
        kb = InlineKeyboardMarkup([
            [
                InlineKeyboardButton("📲 Phone Login", callback_data="add_mode:phone"),
                InlineKeyboardButton("📋 Paste Session", callback_data="add_mode:session"),
            ],
            [InlineKeyboardButton("⬅️ Back", callback_data="adm_login_start")],
        ])
        await query.message.edit_text(
            f"📱 <b>{cat} Account Add Mode</b>\n\nKaun-sa tareeka use karna hai?",
            parse_mode=ParseMode.HTML,
            reply_markup=kb,
        )
        return

    if data == "add_mode:phone":
        cat = context.user_data.get("login_cat", "CHEAP")
        context.user_data["awaiting"] = "login_phone"
        await query.message.edit_text(
            f"📞 <b>{cat} Phone Login</b>\n\n"
            "Phone number bhejein (country apne aap detect ho jayegi):\n"
            "<code>+919876543210</code>",
            parse_mode=ParseMode.HTML,
        )
        return

    if data == "add_mode:session":
        cat = context.user_data.get("login_cat", "CHEAP")
        context.user_data["login_draft"] = {
            "category": cat,
            "api_id": DEFAULT_API_ID,
            "api_hash": DEFAULT_API_HASH,
            "two_fa": "",
            "session_string": "",
        }
        context.user_data["awaiting"] = "paste_session_phone"
        await query.message.edit_text(
            f"📋 <b>{cat} Paste Session</b>\n\n"
            "Step 1/4: Is account ka <b>Phone Number</b> bhejein (jaise <code>+919876543210</code>):",
            parse_mode=ParseMode.HTML,
        )
        return

    if data == "adm_rem_ch_list":
        await send_channel_remove_list(query.message, edit=True)
        return

    if data.startswith("del_ch:"):
        cid = data.split(":", 1)[1]
        db_query("DELETE FROM channels WHERE chat_id = ?", (cid,))
        db_query("DELETE FROM join_requests WHERE chat_id = ?", (cid,))
        await send_channel_remove_list(query.message, edit=True)
        return

    if data == "adm_stock_menu":
        await send_stock_overview(query.message)
        return

    if data.startswith("del_stk:"):
        sid = int(data.split(":")[1])
        db_query("DELETE FROM accounts_stock WHERE id = ?", (sid,))
        await send_stock_overview(query.message)
        return

    prompts = {
        "adm_add_bal": ("add_bal", "💵 Bhejein: <code>USER_ID | AMOUNT</code>"),
        "adm_ded_bal": ("ded_bal", "➖ Bhejein: <code>USER_ID | AMOUNT</code>"),
        "adm_ban_user": ("ban_user", "🚫 Ban karne wale user ka User ID bhejein:"),
        "adm_unban_user": ("unban_user", "✅ Unban karne wale user ka User ID bhejein:"),
        "adm_set_ref": ("set_ref", "🎯 Per referral wallet amount (₹) bhejein (jaise 0.20, 0.50, 1, 2):"),
        "adm_set_upi": ("set_upi", "🏦 Bhejein: <code>UPI_ID | Payment Note</code>"),
        "adm_add_admin": ("add_admin", "👑 Naye admin ka User ID bhejein:"),
        "adm_rem_admin": ("rem_admin", "🚫 Remove karne wale admin ka User ID bhejein:"),
    }
    if data in prompts:
        context.user_data["awaiting"], msg = prompts[data]
        await query.message.reply_text(msg, parse_mode=ParseMode.HTML)


async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message or not update.message.text:
        return
    if not await check_access_allowed(update):
        return
    text = update.message.text.strip()
    user = update.effective_user
    await ensure_user_and_notify(user, context)

    if await process_awaited_input(update, context, text, user):
        return
    if await process_admin_command_input(update, context, text, user):
        return

    if text in MENU_BUTTONS:
        if not await check_force_join(update, context):
            return
        if text == "BUY ACCOUNT":
            await send_buy_account_menu(update.message, edit=False)
        elif text == "ADD BALANCE":
            await send_add_balance_prompt(update.message, context, edit=False)
        elif text == "MY WALLET":
            await send_my_wallet(update.message, user.id, edit=False)
        elif text == "MY ACCOUNTS":
            await send_my_accounts(update.message, user.id, edit=False)
        elif text == "REFER & EARN":
            await send_refer_earn(update.message, context, user.id, edit=False)
        elif text == "SUPPORT":
            await send_support(update.message, user.id, edit=False)
        elif text == "ADMIN PANEL" and is_admin(user.id):
            await update.message.reply_text(
                "🛠️ <b>Admin Control Panel</b>",
                parse_mode=ParseMode.HTML,
                reply_markup=admin_panel_keyboard(),
            )


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE):
    if "Conflict" in str(context.error):
        logger.warning("409 Conflict: Dusra bot instance chal raha hai. Use band karein.")
        return
    logger.error("Unhandled exception:", exc_info=context.error)


def main():
    init_db()
    app = (
        Application.builder()
        .token(BOT_TOKEN)
        .connect_timeout(20.0)
        .read_timeout(30.0)
        .write_timeout(30.0)
        .pool_timeout(20.0)
        .build()
    )

    app.add_handler(CommandHandler("start", start_cmd))
    app.add_handler(ChatJoinRequestHandler(handle_join_request))
    app.add_handler(ChatMemberHandler(handle_chat_member_update, ChatMemberHandler.CHAT_MEMBER))
    app.add_handler(CallbackQueryHandler(handle_callback))
    app.add_handler(MessageHandler(filters.PHOTO | filters.Document.IMAGE, photo_message_handler))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))
    app.add_error_handler(error_handler)

    logger.info("TG Account Sell Bot running for OWNER_ID=%s", OWNER_ID)
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
