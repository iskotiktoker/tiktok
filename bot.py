import asyncio
import logging
import os
import re
import uuid

import yt_dlp
from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ChatMemberStatus, ParseMode
from aiogram.filters import CommandStart
from aiogram.types import (
    CallbackQuery,
    FSInputFile,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)
from aiogram.exceptions import TelegramBadRequest

# ============================================================
#                       НАСТРОЙКИ (config)
# ============================================================

BOT_TOKEN = "8808752843:AAEYIIpPsn3l3JR3p3LUxI2vFTLrA-JpJWU"

REQUIRED_CHANNELS = [
    {"username": "akmatovsl", "title": "Наш канал"},
]


DOWNLOAD_DIR = "downloads"
MAX_FILE_SIZE_MB = 50

os.makedirs(DOWNLOAD_DIR, exist_ok=True)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher()

TIKTOK_RE = re.compile(r"(tiktok\.com)", re.IGNORECASE)
YOUTUBE_RE = re.compile(r"(youtube\.com|youtu\.be)", re.IGNORECASE)
URL_RE = re.compile(r"https?://\S+")


async def check_subscription(user_id: int) -> list[dict]:
    not_subscribed = []
    for channel in REQUIRED_CHANNELS:
        try:
            member = await bot.get_chat_member(
                chat_id=f"@{channel['username']}", user_id=user_id
            )
            if member.status in (
                ChatMemberStatus.LEFT,
                ChatMemberStatus.KICKED,
            ):
                not_subscribed.append(channel)
        except TelegramBadRequest as e:
            logger.warning(f"Не удалось проверить канал {channel['username']}: {e}")
            not_subscribed.append(channel)
    return not_subscribed


def build_subscribe_keyboard(channels: list[dict]) -> InlineKeyboardMarkup:
    buttons = [
        [
            InlineKeyboardButton(
                text=f"📢 {ch['title']}",
                url=f"https://t.me/{ch['username']}",
            )
        ]
        for ch in channels
    ]
    buttons.append(
        [InlineKeyboardButton(text="✅ Я подписался", callback_data="check_sub")]
    )
    return InlineKeyboardMarkup(inline_keyboard=buttons)


@dp.message(CommandStart())
async def cmd_start(message: Message):
    not_subbed = await check_subscription(message.from_user.id)
    if not_subbed:
        await message.answer(
            "👋 Чтобы пользоваться ботом, подпишись на каналы ниже, "
            "затем нажми «Я подписался».",
            reply_markup=build_subscribe_keyboard(not_subbed),
        )
        return

    await message.answer(
        "✅ Привет! Отправь мне ссылку на видео из <b>TikTok</b> или <b>YouTube</b>, "
        "и я скачаю его для тебя."
    )


@dp.callback_query(F.data == "check_sub")
async def callback_check_sub(call: CallbackQuery):
    not_subbed = await check_subscription(call.from_user.id)
    if not_subbed:
        await call.answer("Ты ещё не подписался на все каналы 🙁", show_alert=True)
        return

    await call.message.edit_text(
        "✅ Спасибо за подписку! Теперь отправь мне ссылку на видео "
        "из <b>TikTok</b> или <b>YouTube</b>."
    )
    await call.answer()


@dp.message(F.text)
async def handle_link(message: Message):
    url_match = URL_RE.search(message.text or "")
    if not url_match:
        await message.answer("Отправь, пожалуйста, корректную ссылку на видео 🔗")
        return

    url = url_match.group(0)

    if not (TIKTOK_RE.search(url) or YOUTUBE_RE.search(url)):
        await message.answer("Я умею скачивать только из TikTok и YouTube 🙂")
        return

    not_subbed = await check_subscription(message.from_user.id)
    if not_subbed:
        await message.answer(
            "Для скачивания видео нужно быть подписанным на каналы ниже 👇",
            reply_markup=build_subscribe_keyboard(not_subbed),
        )
        return

    status_msg = await message.answer("⏳ Скачиваю видео...")

    file_id = str(uuid.uuid4())
    output_template = os.path.join(DOWNLOAD_DIR, f"{file_id}.%(ext)s")

    ydl_opts = {
        "outtmpl": output_template,
        "format": "best[ext=mp4]/best",
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "max_filesize": MAX_FILE_SIZE_MB * 1024 * 1024,
    }

    downloaded_path = None
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(url, download=True)
            downloaded_path = ydl.prepare_filename(info)

        if not os.path.exists(downloaded_path):
            await status_msg.edit_text(
                "❌ Не получилось скачать видео. Возможно, оно слишком большое "
                f"(лимит {MAX_FILE_SIZE_MB} МБ) или ссылка недоступна."
            )
            return

        file_size_mb = os.path.getsize(downloaded_path) / (1024 * 1024)
        if file_size_mb > MAX_FILE_SIZE_MB:
            await status_msg.edit_text(
                f"❌ Видео слишком большое ({file_size_mb:.1f} МБ). "
                f"Лимит Telegram-бота — {MAX_FILE_SIZE_MB} МБ."
            )
            return

        await status_msg.edit_text("📤 Отправляю файл...")
        await message.answer_video(FSInputFile(downloaded_path))
        await status_msg.delete()

    except yt_dlp.utils.DownloadError as e:
        logger.error(f"Ошибка скачивания: {e}")
        await status_msg.edit_text(
            "❌ Не удалось скачать видео. Проверь ссылку или попробуй позже."
        )
    except Exception as e:
        logger.exception("Неожиданная ошибка")
        await status_msg.edit_text("❌ Произошла ошибка. Попробуй ещё раз.")
    finally:
        if downloaded_path and os.path.exists(downloaded_path):
            os.remove(downloaded_path)


async def main():
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
