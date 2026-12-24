import asyncio
import math
import os
from datetime import datetime, timedelta, timezone

import requests
from aiogram import Bot, Dispatcher, F, types
from aiogram.filters import CommandStart
from aiogram.exceptions import TelegramConflictError
from aiogram.types import FSInputFile

# Reuse the existing PDF/data functions from main.py.
import main as pdfapp

BOT_TOKEN = os.environ.get("BOT_TOKEN", "").strip()
if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN Environment Variable topilmadi.")

ACCESS_CODE = os.environ.get("ACCESS_CODE", "2008").strip()

try:
    ACCESS_HOURS = float(os.environ.get("ACCESS_HOURS", "2"))
except ValueError:
    ACCESS_HOURS = 2.0

# Render's local filesystem and RAM are ephemeral. When these two variables are
# configured, session expiries also live in durable Upstash storage so a deploy,
# restart or another new app instance does not log users out before two hours.
UPSTASH_URL = os.environ.get("UPSTASH_REDIS_REST_URL", "").strip().rstrip("/")
UPSTASH_TOKEN = os.environ.get("UPSTASH_REDIS_REST_TOKEN", "").strip()
if bool(UPSTASH_URL) != bool(UPSTASH_TOKEN):
    raise RuntimeError(
        "UPSTASH_REDIS_REST_URL va UPSTASH_REDIS_REST_TOKEN birga berilishi kerak."
    )
if UPSTASH_URL and not UPSTASH_URL.startswith("https://"):
    raise RuntimeError("UPSTASH_REDIS_REST_URL https:// bilan boshlanishi kerak.")

BOT_ID = BOT_TOKEN.split(":", 1)[0]
SESSION_KEY_PREFIX = f"ticketbot:{BOT_ID}:session:"
SESSIONS = {}


class SessionStoreError(Exception):
    pass


def _session_key(user_id: int) -> str:
    return f"{SESSION_KEY_PREFIX}{int(user_id)}"


def _upstash_command(*parts):
    if not UPSTASH_URL:
        return None
    response = requests.post(
        UPSTASH_URL,
        headers={"Authorization": f"Bearer {UPSTASH_TOKEN}"},
        json=[str(part) for part in parts],
        timeout=5,
    )
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict):
        raise SessionStoreError("Upstash javobi noto'g'ri.")
    if payload.get("error"):
        raise SessionStoreError(str(payload["error"])[:200])
    return payload.get("result")


def _report_store_error(action: str, exc: Exception):
    detail = str(exc) if isinstance(exc, SessionStoreError) else type(exc).__name__
    print(f"SESSION STORE {action} ERROR: {detail}")


def session_active(user_id: int) -> bool:
    now = datetime.now(timezone.utc)
    expiry = SESSIONS.get(user_id)
    if expiry is not None:
        if now < expiry:
            return True
        SESSIONS.pop(user_id, None)

    if not UPSTASH_URL:
        return False

    # A local cache miss can simply mean Render restarted or deployed. Restore
    # the original expiry from Upstash instead of asking for the code again.
    try:
        stored = _upstash_command("GET", _session_key(user_id))
    except Exception as exc:
        _report_store_error("GET", exc)
        return False

    if stored is None:
        return False
    try:
        expiry = datetime.fromtimestamp(float(stored), tz=timezone.utc)
    except (TypeError, ValueError, OverflowError, OSError):
        return False

    if now >= expiry:
        return False

    SESSIONS[user_id] = expiry
    return True


def open_session(user_id: int):
    now = datetime.now(timezone.utc)
    expiry = now + timedelta(hours=ACCESS_HOURS)
    SESSIONS[user_id] = expiry

    if UPSTASH_URL:
        ttl_seconds = max(1, math.ceil((expiry - now).total_seconds()))
        try:
            _upstash_command(
                "SET",
                _session_key(user_id),
                str(expiry.timestamp()),
                "EX",
                ttl_seconds,
            )
        except Exception as exc:
            _report_store_error("SET", exc)

    return expiry


bot = Bot(BOT_TOKEN)
dp = Dispatcher()


@dp.message(CommandStart())
async def start(message: types.Message):
    user_id = message.from_user.id

    if session_active(user_id):
        await message.answer(
            "✅ Siz allaqachon tizimga kirgansiz.\n\n"
            "Endi 11 qator ma'lumot yuboring."
        )
        return

    await message.answer("🔐 Botga kirish uchun kodni kiriting.")


@dp.message(F.text)
async def handle_text(message: types.Message):
    user_id = message.from_user.id
    text = (message.text or "").strip()

    # The configured access code starts/restarts a fresh session.
    if text == ACCESS_CODE:
        open_session(user_id)
        await message.answer(
            "✅ Muvaffaqiyatli kirdingiz!\n\n"
            f"Bot {ACCESS_HOURS:g} soat faol.\n"
            "Endi ma'lumot yuborishingiz mumkin.\n\n"
            "Muddat tugagach yana kod kiriting."
        )
        return

    if not session_active(user_id):
        await message.answer(
            "🔐 Avval kodni kiriting."
        )
        return

    # Existing PDF behavior from main.py.
    output = None
    try:
        lines = [x.strip() for x in text.splitlines() if x.strip()]
        data = pdfapp.build_data(lines)

        output = pdfapp.BASE_DIR / f"confirmation_{user_id}.pdf"
        pdfapp.build_pdf(data, output)

        doc = FSInputFile(output, filename=f"{data['name']}.pdf")
        await message.answer_document(
            doc,
            caption=f"✅ {data['name']} uchun PDF tayyor!"
        )

    except Exception as exc:
        await message.answer(f"❌ Xatolik:\n{exc}")

    finally:
        if output is not None:
            try:
                output.unlink(missing_ok=True)
            except Exception:
                pass


async def run():
    await bot.delete_webhook(drop_pending_updates=False)
    asyncio.create_task(pdfapp.keepalive_loop())

    while True:
        try:
            print("SECURE BOT IS RUNNING")
            print("ACCESS CODE:", ACCESS_CODE)
            print("ACCESS HOURS:", ACCESS_HOURS)
            if UPSTASH_URL:
                print("SESSION STORE: Upstash persistent sessions enabled")
            else:
                print("SESSION STORE: memory only (restarts clear sessions)")

            await dp.start_polling(
                bot,
                allowed_updates=dp.resolve_used_update_types()
            )
            break

        except TelegramConflictError:
            print(
                "TelegramConflictError: another instance is using this bot token. "
                "Stop the old bot instance."
            )
            await asyncio.sleep(10)

        except asyncio.CancelledError:
            raise

        except Exception as exc:
            print("Polling error:", exc)
            await asyncio.sleep(10)


if __name__ == "__main__":
    asyncio.run(run())
