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

Create a Background Worker (or keep a Web Service if you need its health-check URL), select the branch containing the code, use build command `pip install -r requirements.txt` and start command `python main.py`, then add `BOT_TOKEN` under Environment Variables. The bot polls Telegram; an extra updater bot is not required.

Keep the bot token private. If it has ever been shared publicly, revoke it with BotFather and update the Render environment variable.
