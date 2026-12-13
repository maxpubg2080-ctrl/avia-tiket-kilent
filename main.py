
import asyncio
import http.server
import os
import threading
import time
from pathlib import Path
from datetime import datetime

import fitz
import requests
from aiogram import Bot, Dispatcher, F, types
from aiogram.filters import CommandStart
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
LOGO_URLS = {
    "uzbekistan": "https://raw.githubusercontent.com/maxpubg2080-ctrl/ticketbot/main/uzairways.png",
    "uzairways": "https://raw.githubusercontent.com/maxpubg2080-ctrl/ticketbot/main/uzairways.png",
    "uzbekistan airways": "https://raw.githubusercontent.com/maxpubg2080-ctrl/ticketbot/main/uzairways.png",
    "centrum": "https://api.logobank.uz/media/logos_png/CENTRUM_AIR-01.png",
    "centrum air": "https://api.logobank.uz/media/logos_png/CENTRUM_AIR-01.png",
    "fly khiva": "https://raw.githubusercontent.com/maxpubg2080-ctrl/ticketbot/main/flykhiva.png",
    "flykhiva": "https://raw.githubusercontent.com/maxpubg2080-ctrl/ticketbot/main/flykhiva.png",
}

def normalize_airline(name: str) -> str:
    n = " ".join(name.lower().strip().split())
    if "fly" in n and "khiva" in n:
        return "fly khiva"
    if "centrum" in n:
        return "centrum air"
    if "uzbekistan" in n or "uzairways" in n or n == "hy":
        return "uzbekistan airways"
    return n


def logo_key(name: str):
    n = normalize_airline(name)
    if "fly khiva" == n:
        return "fly khiva"
    if "centrum" in n:
        return "centrum air"
    if "uzbekistan" in n:
        return "uzbekistan airways"
    return n


def find_local_logo(name: str):
    n = normalize_airline(name)
    candidates = []
    if n == "fly khiva":
        candidates = ["flykhiva.png", "fly_khiva.png"]
    elif n == "centrum air":
        # Do not use any old/local centrum_new.png files: earlier versions
        # could contain the wrong logo. Use the dedicated official-logo cache below.
        candidates = ["centrum_air_logo.png", "centrum_air_logo.jpg", "centrum_air_logo.webp"]
    elif n == "uzbekistan airways":
        candidates = ["uzairways.png", "uzbekistan.png", "uzairways.jpg"]
    for fname in candidates:
        p = BASE_DIR / fname
        if p.exists():
            return p
    return None


def get_logo(name: str):
    local = find_local_logo(name)
    if local:
        return local

    key = logo_key(name)
    url = LOGO_URLS.get(key)
    if not url:
        return None

    cache_name = {
        "fly khiva": "flykhiva.png",
        "centrum air": "centrum_air_logo.png",
        "uzbekistan airways": "uzairways.png",
    }.get(key)

    if not cache_name:
        return None

    out = BASE_DIR / cache_name
    try:
        r = requests.get(url, timeout=10)
        r.raise_for_status()
        out.write_bytes(r.content)
        return out
    except Exception:
        return None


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
        cache = path.with_name(path.stem + '_clean.png')
        if cache.exists() and cache.stat().st_mtime >= path.stat().st_mtime:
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


def build_data(lines):
    if len(lines) not in (11, 12):
        raise ValueError(
            "11 yoki 12 qator yuboring:\n"
            "1 Ism-familiya\n2 Jins\n3 Aviakompaniya\n4 Reys kodi\n"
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
    gender = lines[1].strip().upper()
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
        # ReportLab positions text by its baseline. With top-down template
        # coordinates, one font-size below the field top aligns the glyphs to
        # the template's existing value baseline.
        baseline = y0 + size
        c.drawString(x0, H - baseline, str(value))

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
        ((52, 355, 261, 376),  data.get("name", ""),          16.5, NAVY),
        ((284, 359, 304, 373),
         "MR" if data.get("gender") in {"M", "MALE", "MR", "ERKAK"} else "MRS",
         11.5, TEAL),
        ((381, 463, 435, 481), data.get("flight_code", ""),   16.0, NAVY),
        ((381, 527, 459, 543), data.get("tour_date", ""),     16.0, NAVY),
        ((64, 589, 153, 607),  data.get("travel_class", ""),  16.0, NAVY),
        ((231, 590, 252, 606), data.get("baggage", ""),       13.5, NAVY),
        ((398, 590, 414, 606), data.get("hand_luggage", ""),  12.5, NAVY),
    ]
    covers = [LBLUE, LBLUE, LBLUE, LBLUE, LBLUE, LBLUE, WHITE, WHITE,
              LBLUE, LBLUE, LBLUE, LBLUE, LBLUE]
    for (rect, value, size, color), cov in zip(fields, covers):
        cover(rect, cov)
        if value != "":
            put(rect, value, size, color)

    # Replace the template's sample airline mark inside the airline cell.
    # Keep the label above it intact, then center the selected airline logo/name.
    airline_slot = (78, 476, 330, 540)
    # The supplied template already contains a high-quality Uzbekistan Airways
    # mark; preserve it when that airline is selected. Other airlines replace it.
    if normalize_airline(data.get("airline", "")) != "uzbekistan airways":
        cover(airline_slot, LBLUE)
        logo = get_logo(data.get("airline", ""))
        placed = False
        if logo:
            try:
                placed = draw_logo_contained(c, logo, H, 204, 507, 230, 50)
            except Exception:
                placed = False
        if not placed:
            put(airline_slot, data.get("airline", ""), 18, NAVY, bold=True)

    c.save()





def build_pdf(data, output_path: Path):
    if not TEMPLATE.exists():
        raise FileNotFoundError("template.pdf topilmadi.")

    overlay_path = output_path.with_suffix(".overlay.pdf")
    make_overlay(data, overlay_path)

    base = fitz.open(str(TEMPLATE))
    overlay = fitz.open(str(overlay_path))
    base[0].show_pdf_page(base[0].rect, overlay, 0)
    base.save(str(output_path), garbage=4, deflate=True)
    base.close()
    overlay.close()
    overlay_path.unlink(missing_ok=True)
# ---------- Telegram ----------
bot = Bot(BOT_TOKEN)
dp = Dispatcher()


@dp.message(CommandStart())
async def start(message: types.Message):
    await message.answer(
        "Salom!\n\n"
        "11 qator yuboring:\n"
        "Ism-familiya\n"
        "MR/MRS\n"
        "Uzbekistan Airways / Centrum Air / Fly Khiva\n"
        "HY341\n"
        "TAS Tashkent\n"
        "SSH Sharm El Sheikh\n"
        "09:15 23.09.2026\n"
        "13:05 23.09.2026\n"
        "ECONOM yoki BUSINESS\n"
        "30 kg\n"
        "23.09.2026\n"
        "12 Qo'l yuk (8 kg, ixtiyoriy)"
    )


@dp.message(F.text)
async def handle_text(message: types.Message):
    try:
        lines = [x.strip() for x in message.text.splitlines() if x.strip()]
        data = build_data(lines)

        output = BASE_DIR / f'confirmation_{message.from_user.id}.pdf'
        build_pdf(data, output)

        doc = FSInputFile(output, filename=f"{data['name']}.pdf")
        await message.answer_document(
            doc,
            caption=f"✅ {data['name']} uchun PDF tayyor!"
        )
    except Exception as e:
        await message.answer(f"❌ Xatolik:\n{e}")
    finally:
        try:
            output.unlink(missing_ok=True)
        except Exception:
            pass


async def main():
    # Remove any webhook before polling. This prevents a stale webhook from
    # competing with getUpdates.
    await bot.delete_webhook(drop_pending_updates=False)
    asyncio.create_task(keepalive_loop())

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
