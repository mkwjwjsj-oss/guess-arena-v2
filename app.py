
import os
import logging
import threading

import psycopg2
from flask import Flask, jsonify, send_from_directory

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

# =========================
# CONFIG
# =========================

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)

BOT_TOKEN = os.environ["BOT_TOKEN"]
WEBAPP_URL = os.environ["WEBAPP_URL"]
DATABASE_URL = os.environ["DATABASE_URL"]
OWNER_ID = int(os.environ["OWNER_ID"])
PORT = int(os.environ.get("PORT", "10000"))

app = Flask(__name__, static_folder="webapp")


# =========================
# DATABASE
# =========================

def db():
    return psycopg2.connect(DATABASE_URL)


def init_db():
    conn = db()

    try:
        with conn.cursor() as cur:

            cur.execute("""
                CREATE TABLE IF NOT EXISTS players (
                    telegram_id BIGINT PRIMARY KEY,
                    username TEXT,
                    first_name TEXT,
                    status TEXT NOT NULL DEFAULT 'pending',
                    points INTEGER NOT NULL DEFAULT 0,
                    xp INTEGER NOT NULL DEFAULT 0,
                    created_at TIMESTAMPTZ DEFAULT NOW()
                )
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS access_requests (
                    telegram_id BIGINT PRIMARY KEY
                    REFERENCES players(telegram_id)
                    ON DELETE CASCADE,
                    status TEXT NOT NULL DEFAULT 'pending',
                    requested_at TIMESTAMPTZ DEFAULT NOW(),
                    reviewed_at TIMESTAMPTZ
                )
            """)

        conn.commit()
        logging.info("Database initialized successfully")

    finally:
        conn.close()


def get_player(telegram_id):
    conn = db()

    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT status FROM players WHERE telegram_id = %s",
                (telegram_id,)
            )
            return cur.fetchone()

    finally:
        conn.close()


def register_player(user):
    conn = db()

    try:
        with conn.cursor() as cur:

            if user.id == OWNER_ID:
                status = "approved"
            else:
                status = "pending"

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
            """, (
                user.id,
                user.username,
                user.first_name,
                status
            ))

            cur.execute("""
                SELECT status
                FROM players
                WHERE telegram_id = %s
            """, (user.id,))

            player_status = cur.fetchone()[0]

            request_created = False

            if player_status == "pending":

                cur.execute("""
                    INSERT INTO access_requests (
                        telegram_id,
                        status
                    )
                    VALUES (%s, 'pending')
                    ON CONFLICT (telegram_id) DO NOTHING
                """, (user.id,))

                request_created = cur.rowcount == 1

        conn.commit()

        return player_status, request_created

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()


# =========================
# KEYBOARDS
# =========================

def game_keyboard():
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "♛ فتح GUESS ARENA V2",
                web_app=WebAppInfo(url=WEBAPP_URL)
            )
        ]
    ])


def request_keyboard(telegram_id):
    return InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "✅ قبول",
                callback_data=f"approve:{telegram_id}"
            ),
            InlineKeyboardButton(
                "❌ رفض",
                callback_data=f"reject:{telegram_id}"
            )
        ]
    ])


# =========================
# START COMMAND
# =========================

async def start(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    user = update.effective_user

    if user is None or update.effective_message is None:
        return

    try:
        status, request_created = register_player(user)

    except Exception:
        logging.exception("Player registration failed")

        await update.effective_message.reply_text(
            "حدث خطأ أثناء تسجيل الحساب. حاول مرة ثانية."
        )
        return

    if user.id == OWNER_ID:

        await update.effective_message.reply_text(
            "♛ أهلاً بك أيها المالك!\n\n"
            "تم التعرف على حسابك بنجاح.\n"
            "استخدم /owner للوحة الإدارة.\n"
            "استخدم /requests لطلبات الانضمام.",
            reply_markup=game_keyboard()
        )

        return

    if status == "approved":

        await update.effective_message.reply_text(
            "✅ تم قبول حسابك!\n\n"
            "أهلاً بك في GUESS ARENA V2.",
            reply_markup=game_keyboard()
        )

    elif status == "pending":

        await update.effective_message.reply_text(
            "⏳ تم تسجيل طلب انضمامك.\n\n"
            "طلبك بانتظار موافقة المالك."
        )

        if request_created:

            try:
                name = user.first_name or "لا يوجد"
                username = (
                    f"@{user.username}"
                    if user.username
                    else "لا يوجد"
                )

                await context.bot.send_message(
                    chat_id=OWNER_ID,
                    text=(
                        "📩 طلب انضمام جديد\n\n"
                        f"الاسم: {name}\n"
                        f"المستخدم: {username}\n"
                        f"ID: {user.id}"
                    ),
                    reply_markup=request_keyboard(user.id)
                )

            except Exception:
                logging.exception(
                    "Could not notify owner about request"
                )

    else:

        await update.effective_message.reply_text(
            "❌ تم رفض طلب انضمامك."
        )


# =========================
# OWNER COMMAND
# =========================

async def owner_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    user = update.effective_user

    if user is None or user.id != OWNER_ID:
        await update.effective_message.reply_text(
            "هذه الميزة للمالك فقط."
        )
        return

    conn = db()

    try:
        with conn.cursor() as cur:

            cur.execute("SELECT COUNT(*) FROM players")
            total = cur.fetchone()[0]

            cur.execute("""
                SELECT COUNT(*)
                FROM players
                WHERE status = 'approved'
            """)
            approved = cur.fetchone()[0]

            cur.execute("""
                SELECT COUNT(*)
                FROM players
                WHERE status = 'pending'
            """)
            pending = cur.fetchone()[0]

        await update.effective_message.reply_text(
            "♛ لوحة إدارة GUESS ARENA V2\n\n"
            f"👥 إجمالي اللاعبين: {total}\n"
            f"✅ المقبولون: {approved}\n"
            f"⏳ بانتظار الموافقة: {pending}\n\n"
            "📩 /requests - طلبات الانضمام"
        )

    finally:
        conn.close()


# =========================
# REQUESTS COMMAND
# =========================

async def requests_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    user = update.effective_user

    if user is None or user.id != OWNER_ID:
        await update.effective_message.reply_text(
            "هذه الميزة للمالك فقط."
        )
        return

    conn = db()

    try:
        with conn.cursor() as cur:

            cur.execute("""
                SELECT
                    p.telegram_id,
                    p.first_name,
                    p.username
                FROM players p
                JOIN access_requests r
                ON p.telegram_id = r.telegram_id
                WHERE r.status = 'pending'
                ORDER BY r.requested_at ASC
                LIMIT 30
            """)

            requests = cur.fetchall()

    finally:
        conn.close()

    if not requests:

        await update.effective_message.reply_text(
            "لا توجد طلبات انضمام معلقة حاليًا."
        )
        return

    await update.effective_message.reply_text(
        f"📩 طلبات الانضمام المعلقة: {len(requests)}"
    )

    for telegram_id, first_name, username in requests:

        name = first_name or "لا يوجد"
        username_text = (
            f"@{username}"
            if username
            else "لا يوجد"
        )

        await update.effective_message.reply_text(
            f"👤 الاسم: {name}\n"
            f"المستخدم: {username_text}\n"
            f"ID: {telegram_id}",
            reply_markup=request_keyboard(telegram_id)
        )


# =========================
# APPROVE / REJECT
# =========================

async def handle_request(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):

    query = update.callback_query

    if query is None:
        return

    if query.from_user.id != OWNER_ID:

        await query.answer(
            "هذه الأزرار للمالك فقط.",
            show_alert=True
        )
        return

    await query.answer()

    try:
        action, telegram_id_text = query.data.split(":", 1)
        telegram_id = int(telegram_id_text)

    except (ValueError, AttributeError):
        await query.edit_message_text(
            "حدث خطأ في بيانات الطلب."
        )
        return

    if action not in ("approve", "reject"):
        await query.edit_message_text(
            "عملية غير معروفة."
        )
        return

    new_status = (
        "approved" if action == "approve"
        else "rejected"
    )

    conn = db()

    try:
        with conn.cursor() as cur:

            cur.execute("""
                SELECT status
                FROM access_requests
                WHERE telegram_id = %s
            """, (telegram_id,))

            request = cur.fetchone()

            if not request or request[0] != "pending":

                await query.edit_message_text(
                    "تمت معالجة هذا الطلب مسبقًا."
                )
                return

            cur.execute("""
                UPDATE players
                SET status = %s
                WHERE telegram_id = %s
            """, (new_status, telegram_id))

            cur.execute("""
                UPDATE access_requests
                SET status = %s,
                    reviewed_at = NOW()
                WHERE telegram_id = %s
            """, (new_status, telegram_id))

        conn.commit()

    except Exception:
        conn.rollback()
        logging.exception("Request review failed")

        await query.edit_message_text(
            "حدث خطأ أثناء معالجة الطلب."
        )
        return

    finally:
        conn.close()

    if action == "approve":

        await query.edit_message_text(
            f"✅ تمت الموافقة على اللاعب {telegram_id}."
        )

        try:
            await context.bot.send_message(
                chat_id=telegram_id,
                text=(
                    "🎉 تمت الموافقة على طلب انضمامك!\n"
                    "أرسل /start لفتح اللعبة."
                ),
                reply_markup=game_keyboard()
            )

        except Exception:
            logging.exception(
                "Could not notify approved player"
            )

    else:

        await query.edit_message_text(
            f"❌ تم رفض طلب اللاعب {telegram_id}."
        )

        try:
            await context.bot.send_message(
                chat_id=telegram_id,
                text="تم رفض طلب انضمامك إلى GUESS ARENA V2."
            )

        except Exception:
            logging.exception(
                "Could not notify rejected player"
            )


# =========================
# WEB SERVER
# =========================

@app.route("/")
def home():
    return send_from_directory("webapp", "index.html")


@app.route("/health")
def health():
    return jsonify({
        "status": "ok",
        "project": "GUESS ARENA V2"
    })


def run_web():

    app.run(
        host="0.0.0.0",
        port=PORT,
        use_reloader=False
    )


# =========================
# MAIN
# =========================

def main():

    init_db()

    threading.Thread(
        target=run_web,
        daemon=True
    ).start()

    bot = Application.builder().token(BOT_TOKEN).build()

    bot.add_handler(CommandHandler("start", start))
    bot.add_handler(CommandHandler("owner", owner_command))
    bot.add_handler(CommandHandler("requests", requests_command))

    bot.add_handler(
        CallbackQueryHandler(handle_request)
    )

    logging.info("GUESS ARENA V2 is running")

    bot.run_polling()


if __name__ == "__main__":
    main()
