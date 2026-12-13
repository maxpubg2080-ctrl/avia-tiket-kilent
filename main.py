
import asyncio
import http.server
import os
import threading
import time
import uuid
import tempfile
from pathlib import Path
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import fitz
import requests
from aiogram import Bot, Dispatcher, F, types
from aiogram.filters import Command, CommandStart
from aiogram.exceptions import TelegramConflictError
from aiogram.types import FSInputFile
from reportlab.pdfgen import canvas
from reportlab.lib.utils import ImageReader
from PIL import Image, ImageChops
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont


BASE_DIR = Path(__file__).resolve().parent
TEMPLATE = BASE_DIR / "template.pdf"

BOT_TOKEN = os.environ.get("BOT_TOKEN", "").strip()
if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN Environment Variable topilmadi.")

# Monthly shared access code is configured manually in Render Environment.
ACCESS_CODE = os.environ.get("ACCESS_CODE", "").strip()
LICENSE_EXPIRES_AT_RAW = os.environ.get("LICENSE_EXPIRES_AT", "").strip()
ADMIN_TELEGRAM_ID_RAW = os.environ.get("ADMIN_TELEGRAM_ID", "").strip()
LICENSE_TZ = ZoneInfo("Asia/Tashkent")
USER_SESSIONS = {}  # per-user two-hour sessions; reset on process restart
LICENSE_EXPIRES_AT = None
ADMIN_TELEGRAM_ID = None
LICENSE_CONFIG_ERROR = None
LICENSE_EXPIRY_NOTICE_SENT = False

try:
    LICENSE_EXPIRES_AT = date.fromisoformat(LICENSE_EXPIRES_AT_RAW)
except ValueError:
    if LICENSE_EXPIRES_AT_RAW:
        LICENSE_CONFIG_ERROR = "LICENSE_EXPIRES_AT YYYY-MM-DD formatida bo'lishi kerak."

try:
    ADMIN_TELEGRAM_ID = int(ADMIN_TELEGRAM_ID_RAW) if ADMIN_TELEGRAM_ID_RAW else None
except ValueError:
    ADMIN_TELEGRAM_ID = None


def license_is_active() -> bool:
    return bool(
        ACCESS_CODE
        and LICENSE_EXPIRES_AT
        and not LICENSE_CONFIG_ERROR
        and datetime.now(LICENSE_TZ).date() <= LICENSE_EXPIRES_AT
    )


def user_session_active(user_id: int) -> bool:
    expires_at = USER_SESSIONS.get(user_id)
    if expires_at is None:
        return False
    if datetime.now(timezone.utc) >= expires_at:
        USER_SESSIONS.pop(user_id, None)
        return False
    return True


async def user_session_expiry_monitor():
    while True:
        now = datetime.now(timezone.utc)
        for user_id, expires_at in list(USER_SESSIONS.items()):
            if now >= expires_at:
                USER_SESSIONS.pop(user_id, None)
                if license_is_active():
                    try:
                        await bot.send_message(
                            user_id,
                            "⏳ 2 soatlik kirish muddati tugadi. Davom etish uchun oylik kodni qayta kiriting."
                        )
                    except Exception as exc:
                        print(f"Session-expiry message failed for {user_id}: {exc}")
        await asyncio.sleep(30)


async def notify_admin_license_expired():
    global LICENSE_EXPIRY_NOTICE_SENT
    if LICENSE_EXPIRY_NOTICE_SENT or not ADMIN_TELEGRAM_ID:
        return
    LICENSE_EXPIRY_NOTICE_SENT = True
    try:
        await bot.send_message(
            ADMIN_TELEGRAM_ID,
            "⛔ Oylik bot kodi muddati tugadi. Bot foydalanuvchilarga PDF yaratmaydi.\n\n"
            "Render → Environment’da ACCESS_CODE va LICENSE_EXPIRES_AT ni yangilang, "
            "so‘ng redeploy qiling. Yangi kodni foydalanuvchilarga o‘zingiz bering."
        )
    except Exception as exc:
        print(f"Admin expiry notification failed: {exc}")


async def license_expiry_monitor():
    while True:
        if LICENSE_EXPIRES_AT and datetime.now(LICENSE_TZ).date() > LICENSE_EXPIRES_AT:
            await notify_admin_license_expired()
        await asyncio.sleep(60)

# ---------- Web health check / Render ----------
class HealthCheckHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path in ("/", "/health", "/healthz"):
            body = b"Fayzulloh Avia Bilet bot is active!"
            self.send_response(200)
        else:
            body = b"Not found"
            self.send_response(404)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_HEAD(self):
        self.send_response(200 if self.path in ("/", "/health", "/healthz") else 404)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()

    def log_message(self, fmt, *args):
        return


def run_server():
    port = int(os.environ.get("PORT", "10000"))
    server = http.server.ThreadingHTTPServer(("0.0.0.0", port), HealthCheckHandler)
    server.daemon_threads = True
    server.serve_forever()


threading.Thread(target=run_server, daemon=True).start()


def keepalive_request(url: str):
    try:
        r = requests.get(url.rstrip("/") + "/healthz", timeout=8)
        r.close()
    except Exception:
        pass


async def keepalive_loop():
    # Render exposes RENDER_EXTERNAL_URL automatically. While the service is awake,
    # this makes a light inbound request every 10 minutes. An external monitor is
    # still the reliable way to keep a Free service awake after it has already slept.
    url = os.environ.get("KEEPALIVE_URL", "").strip() or os.environ.get("RENDER_EXTERNAL_URL", "").strip()
    if not url:
        return
    interval = max(300, int(os.environ.get("KEEPALIVE_SECONDS", "600")))
    await asyncio.sleep(30)
    while True:
        await asyncio.to_thread(keepalive_request, url)
        await asyncio.sleep(interval)


# ---------- Fonts ----------
REG_FONT = "/usr/share/fonts/truetype/roboto/unhinted/RobotoCondensed-Regular.ttf"
BOLD_FONT = "/usr/share/fonts/truetype/roboto/unhinted/RobotoCondensed-Bold.ttf"

if Path(REG_FONT).exists():
    pdfmetrics.registerFont(TTFont("RobotoCondensed", REG_FONT))
else:
    REG_FONT = None

if Path(BOLD_FONT).exists():
    pdfmetrics.registerFont(TTFont("RobotoCondensed-Bold", BOLD_FONT))
else:
    BOLD_FONT = None

FONT = "RobotoCondensed" if REG_FONT else "Helvetica"
FONT_BOLD = "RobotoCondensed-Bold" if BOLD_FONT else "Helvetica-Bold"

# Prefer the bundled Arial Bold for overlay text: it supports both Latin and
# Cyrillic glyphs (Helvetica/WinAnsi does not), so passenger names render
# correctly on the Fayzulloh template.
ARIAL_BD = BASE_DIR / "arialbd.ttf"
if ARIAL_BD.exists():
    try:
        pdfmetrics.registerFont(TTFont("ArialBd", str(ARIAL_BD)))
        FONT = "ArialBd"
        FONT_BOLD = "ArialBd"
    except Exception:
        pass

BLUE = (0.055, 0.337, 0.635)  # close to the template blue
BLACK = (0.08, 0.08, 0.08)
GREEN = (0.0, 0.50, 0.15)


# ---------- Airline logo support ----------
AIRLINE_ALIASES = {
    "uzbekistan airways": {"uzbekistan", "uzairways", "uzbekistan airways", "hy"},
    "fly khiva": {"fly khiva", "flykhiva", "kh"},
    "centrum air": {"centrum", "centrum air", "c6"},
    "air arabia": {"air arabia", "airarabia", "g9"},
    "egyptair": {"egyptair", "egypt air", "ms"},
    "nile air": {"nile air", "nileair", "np"},
    "flynas": {"flynas", "fly nas", "xy"},
    "flydubai": {"flydubai", "fly dubai", "fz"},
    "flyadeal": {"flyadeal", "fly adeal", "fly ad deal", "f3"},
    "etihad airways": {"etihad", "etihad airways", "ey"},
    "qatar airways": {"qatar", "qatar airways", "qr"},
    "turkish airlines": {"turkish", "turkish airlines", "tk"},
    "emirates": {"emirates", "ek"},
}

LOGO_FILES = {
    "uzbekistan airways": "uzairways.png",
    "fly khiva": "flykhiva.png",
    "centrum air": "centrum.png",
    "air arabia": "logos/air_arabia.png",
    "egyptair": "logos/egyptair.png",
    "nile air": "logos/nile_air.png",
    "flynas": "logos/flynas.png",
    "flydubai": "logos/flydubai.png",
    "flyadeal": "logos/flyadeal.png",
    "etihad airways": "logos/etihad.png",
    "qatar airways": "logos/qatar_airways.png",
    "turkish airlines": "logos/turkish_airlines.png",
    "emirates": "logos/emirates.png",
}


def normalize_airline(name: str) -> str:
    n = " ".join(name.lower().replace("_", " ").replace("-", " ").strip().split())
    for canonical, aliases in AIRLINE_ALIASES.items():
        if n in aliases:
            return canonical
    if "fly" in n and "khiva" in n:
        return "fly khiva"
    if "centrum" in n:
        return "centrum air"
    if "air arabia" in n:
        return "air arabia"
    if "egypt" in n and "air" in n:
        return "egyptair"
    if "nile" in n and "air" in n:
        return "nile air"
    if "flynas" in n or "fly nas" in n:
        return "flynas"
    if "flydubai" in n or "fly dubai" in n:
        return "flydubai"
    if "flyadeal" in n or "fly adeal" in n:
        return "flyadeal"
    if "etihad" in n:
        return "etihad airways"
    if "qatar" in n:
        return "qatar airways"
    if "turkish" in n:
        return "turkish airlines"
    if "emirates" in n:
        return "emirates"
    return n


def logo_key(name: str):
    return normalize_airline(name)


def find_local_logo(name: str):
    relative = LOGO_FILES.get(normalize_airline(name))
    if not relative:
        return None
    path = BASE_DIR / relative
    return path if path.is_file() else None


def get_logo(name: str):
    # Logos are bundled in the repository so ticket generation never depends
    # on external image sites or races while downloading a logo.
    return find_local_logo(name)


# Maximum logo bounding boxes (width, height), points.
# Each logo is fitted inside its box with the original aspect ratio preserved.
LOGO_SIZE_TOP = {
    "uzbekistan airways": (128, 30),
    "centrum air": (132, 29),
    "fly khiva": (132, 30),
}
LOGO_SIZE_BOTTOM = {
    # Bottom logos sit a little lower and slightly shorter vertically so the
    # flight code below always has clear space. Aspect ratio is preserved.
    "uzbekistan airways": (100, 21),
    "centrum air": (102, 19),
    "fly khiva": (104, 22),
}


def trimmed_logo_path(path: Path):
    """Remove white/transparent margins and make near-white background transparent."""
    try:
        cache_dir = Path(tempfile.gettempdir()) / "avia_pdf_logo_cache"
        cache_dir.mkdir(parents=True, exist_ok=True)
        cache_name = f"{path.parent.name}_{path.stem}_{path.stat().st_mtime_ns}_clean.png"
        cache = cache_dir / cache_name
        if cache.exists():
            return cache
        img = Image.open(path).convert('RGBA')
        px = img.load()
        for y in range(img.height):
            for x in range(img.width):
                r, g, b, a = px[x, y]
                if a == 0:
                    continue
                # Remove white/near-white background only; keep logo colors intact.
                if r >= 245 and g >= 245 and b >= 245:
                    px[x, y] = (255, 255, 255, 0)
        alpha = img.getchannel('A')
        bbox = alpha.getbbox()
        if bbox:
            img = img.crop(bbox)
        img.save(cache)
        return cache
    except Exception:
        return path

def draw_logo_contained(c, logo_path: Path, page_h, cx, cy_from_top, max_w, max_h):
    """Fit a logo into a bounding box without stretching it."""
    img = ImageReader(str(trimmed_logo_path(logo_path)))
    iw, ih = img.getSize()
    if not iw or not ih:
        return False
    scale = min(max_w / float(iw), max_h / float(ih))
    dw, dh = iw * scale, ih * scale
    x = cx - dw / 2
    y = page_h - cy_from_top - dh / 2
    c.drawImage(img, x, y, width=dw, height=dh, mask='auto', preserveAspectRatio=True)
    return True


# ---------- Input parsing ----------
def parse_datetime_line(line: str):
    parts = line.strip().split()
    if len(parts) < 2:
        raise ValueError(
            "Vaqt qatori noto'g'ri. Masalan: 09:15 23.09.2026"
        )
    time_part = parts[0]
    date_part = parts[-1]
    datetime.strptime(date_part, "%d.%m.%Y")
    if ":" not in time_part:
        raise ValueError(
            "Vaqt qatori noto'g'ri. Masalan: 09:15 23.09.2026"
        )
    return time_part, date_part


def parse_location(value: str):
    value = " ".join(value.strip().split())
    bits = value.split(maxsplit=1)
    if len(bits) >= 2 and len(bits[0]) == 3 and bits[0].isalnum():
        return bits[0].upper(), bits[1]
    return "", value


def clean_baggage(value: str):
    value = value.strip()
    # 30 kg / 30 KG / 30
    return value.upper().replace("KG", "").strip()


def normalize_class(value: str):
    v = value.strip().upper()
    if v.startswith("BUS"):
        return "BUSINESS"
    return "ECONOM"


def normalize_gender(value: str) -> str:
    v = " ".join(value.strip().upper().split())
    aliases = {
        "MR": "MR", "M": "MR", "MALE": "MR", "ERKAK": "MR",
        "MRS": "MRS", "F": "MRS", "FEMALE": "MRS", "AYOL": "MRS",
        "CHD": "CHD", "CHILD": "CHD", "BOLA": "CHD",
        "INF": "INF", "INFANT": "INF", "GO'DAK": "INF", "GODAK": "INF",
    }
    if v not in aliases:
        raise ValueError("2-qatorga MR, MRS, CHD yoki INF yozing.")
    return aliases[v]


def build_data(lines):
    if len(lines) not in (11, 12):
        raise ValueError(
            "11 yoki 12 qator yuboring:\n"
            "1 Ism-familiya\n2 Jins (MR/MRS/CHD/INF)\n3 Aviakompaniya\n4 Reys kodi\n"
            "5 Jo'nash joyi\n6 Yetib borish joyi\n7 Uchish vaqt+sanasi\n"
            "8 Yetib borish vaqt+sanasi\n9 ECONOM/BUSINESS\n10 Bagaj(kg)\n11 Sana\n12 Qo'l yuk(kg, ixtiyoriy)"
        )

    # Yangi format:
    # 0 name
    # 1 gender
    # 2 airline
    # 3 flight code
    # 4 from
    # 5 to
    # 6 dep datetime
    # 7 arr datetime
    # 8 class
    # 9 baggage
    # 10 tour date

    name = lines[0].strip()
    gender = normalize_gender(lines[1])
    airline = lines[2].strip()
    flight_code = lines[3].strip().upper()
    from_code, from_city = parse_location(lines[4])
    to_code, to_city = parse_location(lines[5])
    dep_time, dep_date = parse_datetime_line(lines[6])
    arr_time, arr_date = parse_datetime_line(lines[7])
    travel_class = normalize_class(lines[8])
    baggage = clean_baggage(lines[9])
    tour_date = lines[10].strip()
    hand_luggage = clean_baggage(lines[11].strip()) if len(lines) >= 12 else "8"

    # Sana to'g'ri formatda ekanini tekshiramiz.
    datetime.strptime(tour_date, "%d.%m.%Y")

    return {
        "name": name,
        "gender": gender,
        "airline": airline,
        "flight_code": flight_code,
        "from_code": from_code,
        "from_city": from_city,
        "to_code": to_code,
        "to_city": to_city,
        "dep_time": dep_time,
        "dep_date": dep_date,
        "arr_time": arr_time,
        "arr_date": arr_date,
        "travel_class": travel_class,
        "baggage": baggage,
        "tour_date": tour_date,
        "hand_luggage": hand_luggage,
    }


# ---------- PDF generation ----------
def make_overlay(data, overlay_path: Path):
    # Overlay canvas is sized to match the Fayzulloh itinerary template exactly
    # so each dynamic field lands on top of the matching cell.
    W, H = 594.96, 841.92
    c = canvas.Canvas(str(overlay_path), pagesize=(W, H))

    NAVY = (0.078, 0.157, 0.373)    # #14285f  headings / values
    TEAL = (0.059, 0.498, 0.471)    # #0f7f78  section labels / MR-MRS
    LBLUE = (0.949, 0.965, 0.984)   # #f2f6fb  light-blue cells
    WHITE = (1.0, 1.0, 1.0)

    def cover(rect, color):
        x0, y0, x1, y1 = rect
        c.setFillColorRGB(*color)
        c.rect(x0, H - y1, x1 - x0, y1 - y0, stroke=0, fill=1)

    def put(rect, value, size, color, bold=False):
        x0, y0, x1, y1 = rect
        c.setFillColorRGB(*color)
        c.setFont(FONT_BOLD if bold else FONT, size)
        baseline = y0 + size
        c.drawString(x0, H - baseline, str(value))

    def put_fitted(rect, value, size, min_size, color, bold=False):
        x0, y0, x1, _ = rect
        text = str(value)
        font = FONT_BOLD if bold else FONT
        max_width = x1 - x0 - 3
        while size > min_size and pdfmetrics.stringWidth(text, font, size) > max_width:
            size -= 0.25
        c.setFillColorRGB(*color)
        c.setFont(font, size)
        c.drawString(x0, H - (y0 + size), text)

    # Each dynamic field: (placeholder rect, value, font size, text colour).
    # We first paint the cell colour over the template's sample value, then draw
    # the real value in the exact same place.
    fields = [
        ((55, 210, 126, 248),  data.get("from_code", ""),     33.0, NAVY),
        ((154, 222, 212, 245), data.get("dep_time", ""),      23.0, NAVY),
        ((55, 276, 187, 291),  data.get("from_city", ""),     12.5, NAVY),
        ((317, 210, 386, 248), data.get("to_code", ""),       33.0, NAVY),
        ((413, 222, 472, 245), data.get("arr_time", ""),      23.0, NAVY),
        ((317, 276, 394, 291), data.get("to_city", ""),       12.5, NAVY),
        ((52, 355, 268, 376),  data.get("name", ""),          16.5, NAVY),
        ((381, 463, 435, 481), data.get("flight_code", ""),   16.0, NAVY),
        ((381, 527, 459, 543), data.get("tour_date", ""),     16.0, NAVY),
        ((64, 589, 153, 607),  data.get("travel_class", ""),  16.0, NAVY),
        ((231, 590, 252, 606), data.get("baggage", ""),       13.5, NAVY),
        ((398, 590, 414, 606), data.get("hand_luggage", ""),  12.5, NAVY),
    ]
    covers = [LBLUE, LBLUE, LBLUE, LBLUE, LBLUE, LBLUE, WHITE,
              LBLUE, LBLUE, LBLUE, LBLUE, LBLUE]
    for (rect, value, size, color), cov in zip(fields, covers):
        cover(rect, cov)
        if value != "":
            if rect[0] == 52 and rect[1] == 355:
                put_fitted(rect, value, size, 10.0, color, bold=True)
            else:
                put(rect, value, size, color)

    # Keep the passenger category inside the existing capsule. Supports adult,
    # child and infant codes instead of silently converting everything to MRS.
    gender_rect = (274.125, 357.375, 314.625, 376.125)
    x0, y0, x1, y1 = gender_rect
    # Paint over the original capsule, including its outline and sample text,
    # then redraw a clean matching pill so MR/MRS/CHD/INF cannot cross its lines.
    cover((x0 - 0.8, y0 - 0.8, x1 + 0.8, y1 + 0.8), WHITE)
    c.setLineWidth(0.75)
    c.setStrokeColorRGB(*TEAL)
    c.setFillColorRGB(0.906, 0.953, 0.945)
    c.roundRect(x0, H - y1, x1 - x0, y1 - y0, 9.3, stroke=1, fill=1)
    c.setFillColorRGB(*TEAL)
    c.setFont(FONT_BOLD, 9.5)
    c.drawCentredString((x0 + x1) / 2, H - (y0 + 12.0), data.get("gender", "MRS"))

    # Replace the template's sample airline mark inside the airline cell.
    # Keep the label above it intact, then center the selected airline logo/name.
    airline_slot = (81, 471, 329, 535)
    # The supplied template already contains a high-quality Uzbekistan Airways
    # mark; preserve it when that airline is selected. Other airlines replace it.
    if normalize_airline(data.get("airline", "")) != "uzbekistan airways":
        cover(airline_slot, LBLUE)
        logo = get_logo(data.get("airline", ""))
        placed = False
        if logo:
            try:
                placed = draw_logo_contained(c, logo, H, 205, 503, 230, 48)
            except Exception:
                placed = False
        if not placed:
            put_fitted(airline_slot, data.get("airline", ""), 18, 9, NAVY, bold=True)

    c.save()





def build_pdf(data, output_path: Path):
    if not TEMPLATE.exists():
        raise FileNotFoundError("template.pdf topilmadi.")

    overlay_path = output_path.with_suffix(".overlay.pdf")
    make_overlay(data, overlay_path)

    base = fitz.open(str(TEMPLATE))
    overlay = fitz.open(str(overlay_path))
    base[0].show_pdf_page(base[0].rect, overlay, 0)
    base.save(str(output_path), garbage=4, deflate=True,
              deflate_images=True, deflate_fonts=True)
    base.close()
    overlay.close()
    overlay_path.unlink(missing_ok=True)
# ---------- Telegram ----------
bot = Bot(BOT_TOKEN)
dp = Dispatcher()


@dp.message(Command("myid"))
async def show_my_id(message: types.Message):
    await message.answer(
        f"Telegram ID: {message.from_user.id}\n"
        "Bu raqamni Render Environment’dagi ADMIN_TELEGRAM_ID qiymatiga kiriting."
    )


@dp.message(CommandStart())
async def start(message: types.Message):
    if not license_is_active():
        if LICENSE_EXPIRES_AT and datetime.now(LICENSE_TZ).date() > LICENSE_EXPIRES_AT:
            await notify_admin_license_expired()
            await message.answer("⛔ Botning oylik kodi muddati tugagan. Yangilanishini kuting.")
        elif user_session_active(message.from_user.id):
            USER_SESSIONS.pop(message.from_user.id, None)
            await message.answer("⛔ Bot hozir faolsiz. Admin sozlamalarni yangilashi kerak.")
        else:
            await message.answer("⛔ Bot hozir faolsiz. Admin sozlamalarni tekshirishi kerak.")
        return

    if user_session_active(message.from_user.id):
        await message.answer(
            "✅ Kod tasdiqlangan.\n\n"
            "11 yoki 12 qator ma'lumot yuboring:\n"
            "1 Ism-familiya\n2 MR/MRS/CHD/INF\n"
            "3 Aviakompaniya\n4 Reys kodi\n5 Jo'nash joyi\n"
            "6 Yetib borish joyi\n7 Uchish vaqti va sanasi\n"
            "8 Yetib borish vaqti va sanasi\n9 ECONOM/BUSINESS\n"
            "10 Bagaj(kg)\n11 Sana\n12 Qo'l yuki(kg, ixtiyoriy)"
        )
    else:
        await message.answer("🔐 Botdan foydalanish uchun shu oygi kodni kiriting:")


@dp.message(F.text)
async def handle_text(message: types.Message):
    text = (message.text or "").strip()
    user_id = message.from_user.id

    if text.startswith("/myid"):
        await show_my_id(message)
        return

    if not license_is_active():
        if LICENSE_EXPIRES_AT and datetime.now(LICENSE_TZ).date() > LICENSE_EXPIRES_AT:
            await notify_admin_license_expired()
            await message.answer("⛔ Oylik kod muddati tugagan. Admin yangi kod qo'shishini kuting.")
        else:
            await message.answer("⛔ Bot faolsiz. Admin Render sozlamalarini tekshirishi kerak.")
        return

    if not user_session_active(user_id):
        if text == ACCESS_CODE:
            USER_SESSIONS[user_id] = datetime.now(timezone.utc) + timedelta(hours=2)
            await message.answer(
                "✅ Kod to'g'ri. Botdan 2 soat foydalanishingiz mumkin.\n"
                f"Oylik kod amal qiladi: {LICENSE_EXPIRES_AT.isoformat()} gacha.\n\n"
                "Endi chipta ma'lumotlarini 11 yoki 12 qator ko'rinishida yuboring."
            )
        else:
            await message.answer("🔐 Kod noto'g'ri yoki 2 soatlik muddat tugagan. Oylik kodni qayta kiriting.")
        return

    output = None
    try:
        lines = [x.strip() for x in text.splitlines() if x.strip()]
        data = build_data(lines)

        output = BASE_DIR / f'confirmation_{user_id}_{uuid.uuid4().hex}.pdf'
        build_pdf(data, output)

        doc = FSInputFile(output, filename=f"{data['name']}.pdf")
        await message.answer_document(
            doc,
            caption=f"✅ {data['name']} uchun PDF tayyor!"
        )
    except Exception as e:
        await message.answer(f"❌ Xatolik:\n{e}")
    finally:
        if output is not None:
            try:
                output.unlink(missing_ok=True)
            except Exception:
                pass


async def main():
    # Remove any webhook before polling. This prevents a stale webhook from
    # competing with getUpdates.
    await bot.delete_webhook(drop_pending_updates=False)
    asyncio.create_task(keepalive_loop())
    asyncio.create_task(license_expiry_monitor())
    asyncio.create_task(user_session_expiry_monitor())
    if not ACCESS_CODE or not LICENSE_EXPIRES_AT or LICENSE_CONFIG_ERROR:
        print("Monthly access code is not fully configured in Render Environment.")

    backoff = 5
    while True:
        try:
            await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
            break
        except TelegramConflictError:
            print("TelegramConflictError: another bot instance is polling. Retrying...")
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 60)
        except (asyncio.CancelledError, KeyboardInterrupt):
            raise
        except Exception as exc:
            print(f"Polling error: {exc}. Retrying in {backoff}s...")
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 60)


if __name__ == "__main__":
    asyncio.run(main())
