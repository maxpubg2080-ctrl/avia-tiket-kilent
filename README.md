# Fayzulloh Avia Bilet bot

Telegram bot that creates itinerary-confirmation PDFs from the bundled `template.pdf`.

## Run locally

1. Use Python 3.13.4 (pinned in `.python-version`).
2. Install dependencies: `pip install -r requirements.txt`.
3. Set the Telegram token as `BOT_TOKEN` in the environment; do not put it in source code.
4. Start with `python main.py`.

## Ticket input

The passenger category accepts `MR`, `MRS`, `CHD`, or `INF`. Airline logos are bundled locally for Uzbekistan Airways, Fly Khiva, Centrum Air, Air Arabia, EgyptAir, Nile Air, Flynas, flydubai, flyadeal, Etihad Airways, Qatar Airways, Turkish Airlines, and Emirates. See `logos/SOURCES.txt` for the added logo asset sources.

PDF generation uses a unique temporary filename per request to avoid overlapping simultaneous messages. The template's oversized embedded image is optimized to reduce the generated PDF size while preserving the layout.

## Deploy to Render

Create a Background Worker (or keep a Web Service if you need its health-check URL), select the branch containing the code, use build command `pip install -r requirements.txt` and start command `python main.py`, then set these Environment Variables:

- `BOT_TOKEN`: Telegram bot token.
- `ACCESS_CODE`: current monthly shared access code. Each user enters it to open a two-hour session; the bot sends a reminder when the two hours end.
- `LICENSE_EXPIRES_AT`: last active date in `YYYY-MM-DD` format, evaluated in Tashkent time. Update the code and date manually each month; after the date, PDF requests are blocked.
- `ADMIN_TELEGRAM_ID`: optional but required for expiry alerts. Send `/myid` to the bot and put the returned number here. The bot must have received `/myid` from the admin before it can send a Telegram alert.

Authorized users are held in memory; after a Render restart/redeploy, they enter the current code again. The bot polls Telegram; an extra updater bot is not required.

Keep the bot token and access code private. If a token has ever been shared publicly, revoke it with BotFather and update the Render environment variable.

## Render (avia-tiket-kilent-1, Docker)

Bu servis Docker runtime bilan ishlaydi (`Dockerfile`: `python main.py`,
bot `$PORT` orqali `/health` beradi). Deploydan oldin **Environment**
bo'limida quyidagilar to'ldirilgan bo'lsin:

| Key | Izoh |
| --- | --- |
| `BOT_TOKEN` | Fayzulloh Avia botining tokeni (faqat dashboardga yoziladi) |
| `ACCESS_CODE` | Shu oygi kirish kodi |
| `LICENSE_EXPIRES_AT` | Oxirgi faol sana, format `YYYY-MM-DD` (masalan `2027-01-14`) |
| `ADMIN_TELEGRAM_ID` | Ixtiyoriy; botga `/myid` yuborib olinadi |

Diqqat: bitta `BOT_TOKEN` bilan faqat bitta bot instansi ishlasin.
Bot boshqa joyda ham polling qilsa, `TelegramConflictError` chiqadi va
`/start` javobsiz qolishi mumkin.

Logsda `Monthly access code is not fully configured...` chiqsa,
`ACCESS_CODE` yoki `LICENSE_EXPIRES_AT` to'ldirilmagan degani.
