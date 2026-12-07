
import os
import logging
import threading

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
    ContextTypes,
)

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)

BOT_TOKEN = os.environ["BOT_TOKEN"]
WEBAPP_URL = os.environ["WEBAPP_URL"]
OWNER_ID = int(os.environ["OWNER_ID"])
PORT = int(os.environ.get("PORT", "10000"))

app = Flask(__name__, static_folder="webapp")


@app.route("/")
def home():
    return send_from_directory("webapp", "index.html")


@app.route("/health")
def health():
    return jsonify({
        "status": "ok",
        "project": "GUESS ARENA V2"
    })


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user

    if user is None:
        return

    is_owner = user.id == OWNER_ID

    keyboard = InlineKeyboardMarkup([
        [
            InlineKeyboardButton(
                "♛ فتح GUESS ARENA V2",
                web_app=WebAppInfo(url=WEBAPP_URL)
            )
        ]
    ])

    if is_owner:
        message = (
            "♛ أهلًا بك أيها المالك!\n\n"
            "تم التعرف على حساب المالك بنجاح.\n"
            "GUESS ARENA V2 جاهزة للإعداد."
        )
    else:
        message = (
            "♛ أهلًا بك في GUESS ARENA V2\n\n"
            "ساحة التحدي الجديدة جاهزة للانطلاق!"
        )

    await update.message.reply_text(
        message,
        reply_markup=keyboard
    )


async def owner_command(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE
):
    user = update.effective_user

    if user is None or user.id != OWNER_ID:
        await update.message.reply_text(
            "هذه الميزة مخصصة للمالك فقط."
        )
        return

    await update.message.reply_text(
        "♛ لوحة المالك\n\n"
        "حالة البوت: يعمل\n"
        "المشروع: GUESS ARENA V2\n"
        "صلاحية المالك: مفعّلة\n\n"
        "سيتم إضافة أدوات الإدارة في الخطوات القادمة."
    )


def run_web():
    app.run(
        host="0.0.0.0",
        port=PORT,
        use_reloader=False
    )


def main():
    threading.Thread(
        target=run_web,
        daemon=True
    ).start()

    bot = Application.builder().token(BOT_TOKEN).build()

    bot.add_handler(CommandHandler("start", start))
    bot.add_handler(CommandHandler("owner", owner_command))

    logging.info("GUESS ARENA V2 is running")

    bot.run_polling()


if __name__ == "__main__":
    main()
