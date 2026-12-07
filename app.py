
import os
import logging
import threading
from contextlib import contextmanager

import psycopg2
from psycopg2.extras import RealDictCursor

from flask import Flask, jsonify

from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    WebAppInfo,
)
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    ContextTypes,
)

# ---------------- CONFIG ----------------

BOT_TOKEN = os.environ["BOT_TOKEN"]
DATABASE_URL = os.environ["DATABASE_URL"]
WEBAPP_URL = os.environ["WEBAPP_URL"].rstrip("/")
OWNER_ID = int(os.environ["OWNER_ID"])

logging.basicConfig(
    format="%(asctime)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)

app = Flask(__name__)


# ---------------- DATABASE ----------------

@contextmanager
def db():
    conn = psycopg2.connect(DATABASE_URL)
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()



def init_db():
    with db() as conn:
        with conn.cursor() as cur:

            cur.execute("""
                CREATE TABLE IF NOT EXISTS players (
                    telegram_id BIGINT PRIMARY KEY,
                    username TEXT,
                    first_name TEXT,
                    status TEXT DEFAULT 'pending',
                    points INTEGER DEFAULT 0,
                    xp INTEGER DEFAULT 0,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)

            cur.execute("""
                ALTER TABLE players
                ADD COLUMN IF NOT EXISTS first_name TEXT
            """)

            cur.execute("""
                ALTER TABLE players
                ALTER COLUMN created_at
                SET DEFAULT CURRENT_TIMESTAMP
            """)

            cur.execute("""
                UPDATE players
                SET created_at = CURRENT_TIMESTAMP
                WHERE created_at IS NULL
            """)


            cur.execute("""
                UPDATE players
                SET created_at = CURRENT_TIMESTAMP
                WHERE created_at IS NULL
            """)

            # إصلاح الجداول القديمة دون حذف بياناتها
            cur.execute("""
                ALTER TABLE players
                ADD COLUMN IF NOT EXISTS first_name TEXT
            """)

            cur.execute("""
                ALTER TABLE players
                ADD COLUMN IF NOT EXISTS username TEXT
            """)

            cur.execute("""
                ALTER TABLE players
                ADD COLUMN IF NOT EXISTS status TEXT DEFAULT 'pending'
            """)

            cur.execute("""
                ALTER TABLE players
                ADD COLUMN IF NOT EXISTS points INTEGER DEFAULT 0
            """)

            cur.execute("""
                ALTER TABLE players
                ADD COLUMN IF NOT EXISTS xp INTEGER DEFAULT 0
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS access_requests (
                    telegram_id BIGINT PRIMARY KEY
                        REFERENCES players(telegram_id) ON DELETE CASCADE,
                    status TEXT DEFAULT 'pending',
                    requested_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    reviewed_at TIMESTAMP
                )
            """)

    logging.info("Database initialized successfully")


# ---------------- PLAYER REGISTRATION ----------------

def register_player(user):
    with db() as conn:
        with conn.cursor() as cur:

            cur.execute("""
                INSERT INTO players (
                    telegram_id,
                    username,
                    first_name,
                    status
                )
                VALUES (%s, %s, %s, %s)
                ON CONFLICT (telegram_id)
                DO UPDATE SET
                    username = EXCLUDED.username,
                    first_name = EXCLUDED.first_name
                RETURNING status
            """, (
                user.id,
                user.username,
                user.first_name,
                "approved" if user.id == OWNER_ID else "pending",
            ))

            row = cur.fetchone()
            status = row[0]

            if user.id != OWNER_ID and status == "pending":
                cur.execute("""
                    INSERT INTO access_requests (telegram_id, status)
                    VALUES (%s, 'pending')
                    ON CONFLICT (telegram_id)
                    DO UPDATE SET
                        status = 'pending',
                        requested_at = CURRENT_TIMESTAMP
                    WHERE access_requests.status != 'pending'
                """, (user.id,))

            return status


# ---------------- KEYBOARDS ----------------

def approved_keyboard():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "🎮 دخول GUESS ARENA",
                web_app=WebAppInfo(url=WEBAPP_URL)
            )
        ]
    ])


def request_keyboard(user_id):
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "✅ قبول",
                callback_data=f"approve:{user_id}"
            ),
            InlineKeyboardButton(
                "❌ رفض",
                callback_data=f"reject:{user_id}"
            ),
        ]
    ])


# ---------------- START ----------------

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user

    try:
        status = register_player(user)

        if user.id == OWNER_ID:
            await update.message.reply_text(
                "👑 أهلاً بك يا مدير GUESS ARENA V2.",
                reply_markup=approved_keyboard(),
            )
            return

        if status == "approved":
            await update.message.reply_text(
                "✅ تم قبول حسابك!\nاضغط للدخول إلى اللعبة.",
                reply_markup=approved_keyboard(),
            )
            return

        if status == "rejected":
            await update.message.reply_text(
                "❌ تم رفض طلب الدخول."
            )
            return

        await update.message.reply_text(
            "⏳ تم تسجيل طلبك، انتظر موافقة المدير."
        )

        await context.bot.send_message(
            chat_id=OWNER_ID,
            text=(
                "👤 طلب انضمام جديد\n\n"
                f"الاسم: {user.first_name}\n"
                f"المعرف: @{user.username or 'بدون'}\n"
                f"ID: {user.id}"
            ),
            reply_markup=request_keyboard(user.id),
        )

    except Exception:
        logging.exception("Player registration failed")
        await update.message.reply_text(
            "حدث خطأ أثناء تسجيل الحساب. حاول مرة ثانية."
        )


# ---------------- OWNER COMMANDS ----------------

async def owner(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != OWNER_ID:
        await update.message.reply_text("هذه الميزة للمدير فقط.")
        return

    with db() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT
                    COUNT(*),
                    COUNT(*) FILTER (WHERE status = 'approved'),
                    COUNT(*) FILTER (WHERE status = 'pending')
                FROM players
            """)
            total, approved, pending = cur.fetchone()

    await update.message.reply_text(
        "👑 لوحة إدارة GUESS ARENA V2\n\n"
        f"👥 إجمالي اللاعبين: {total}\n"
        f"✅ المقبولين: {approved}\n"
        f"⏳ بانتظار الموافقة: {pending}\n\n"
        "استخدم /requests لمراجعة الطلبات."
    )


async def requests_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != OWNER_ID:
        await update.message.reply_text("هذه الميزة للمدير فقط.")
        return

    with db() as conn:
        with conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("""
                SELECT telegram_id, username, first_name
                FROM players
                WHERE status = 'pending'
                ORDER BY created_at ASC
            """)
            players = cur.fetchall()

    if not players:
        await update.message.reply_text("لا توجد طلبات معلقة حالياً.")
        return

    for player in players:
        user_id = player["telegram_id"]
        name = player["first_name"] or "بدون اسم"
        username = player["username"] or "بدون معرف"

        await update.message.reply_text(
            f"👤 {name}\n@{username}\nID: {user_id}",
            reply_markup=request_keyboard(user_id),
        )


# ---------------- APPROVE / REJECT ----------------

async def handle_request(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    query = update.callback_query

    if query.from_user.id != OWNER_ID:
        await query.answer("هذه الأزرار للمدير فقط.", show_alert=True)
        return

    await query.answer()

    action, user_id_text = query.data.split(":")
    user_id = int(user_id_text)

    if action == "approve":
        new_status = "approved"
    elif action == "reject":
        new_status = "rejected"
    else:
        return

    with db() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                UPDATE players
                SET status = %s
                WHERE telegram_id = %s
            """, (new_status, user_id))

            cur.execute("""
                UPDATE access_requests
                SET status = %s,
                    reviewed_at = CURRENT_TIMESTAMP
                WHERE telegram_id = %s
            """, (new_status, user_id))

    if new_status == "approved":
        await context.bot.send_message(
            chat_id=user_id,
            text="✅ تمت الموافقة على حسابك!",
            reply_markup=approved_keyboard(),
        )
        await query.edit_message_text("✅ تمت الموافقة على اللاعب.")
    else:
        await context.bot.send_message(
            chat_id=user_id,
            text="❌ تم رفض طلب الدخول."
        )
        await query.edit_message_text("❌ تم رفض اللاعب.")


# ---------------- FLASK ----------------

@app.route("/")
def home():
    return "GUESS ARENA V2 is running"


@app.route("/health")
def health():
    return jsonify({"status": "ok"})


def run_flask():
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 10000)))


# ---------------- MAIN ----------------

def main():
    init_db()

    threading.Thread(
        target=run_flask,
        daemon=True
    ).start()

    bot = Application.builder().token(BOT_TOKEN).build()

    bot.add_handler(CommandHandler("start", start))
    bot.add_handler(CommandHandler("owner", owner))
    bot.add_handler(CommandHandler("requests", requests_cmd))
    bot.add_handler(CallbackQueryHandler(handle_request))

    logging.info("GUESS ARENA V2 is running")

    bot.run_polling()


if __name__ == "__main__":
    main()
