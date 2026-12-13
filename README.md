# Fayzulloh Avia Bilet bot

Telegram bot that creates itinerary-confirmation PDFs using `template.pdf`.

## Run locally

1. Install Python 3.11 or newer and dependencies: `pip install -r requirements.txt`
2. Set the Telegram bot token as `BOT_TOKEN` (do not put it in source code).
3. Start the bot: `python main.py`

## Deploy to Render

Create a **Background Worker** from this repository and select the branch that contains this version of the code. Set the build command to `pip install -r requirements.txt`, the start command to `python main.py`, and add `BOT_TOKEN` under Environment Variables. No public web service is needed for Telegram polling; the app also opens a small health-check port when Render provides `PORT`.

Keep the bot token private. If it has ever been shared publicly, revoke it with BotFather and update the Render environment variable.
