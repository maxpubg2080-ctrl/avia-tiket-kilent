# avia-tiket-kilent — Telegram aviachipta PDF bot

Telegram bot: foydalanuvchi kodni (`2008`) kiritadi, 2 soat davomida
11 yoki 12 qator chipta ma'lumotini yuboradi, bot tayyor PDFni
hujjat sifatida qaytaradi.

> Bu repo avval `ticketbot` reposidagi bot bilan bir xil kodni
> ishga tushiradi. Ikkala joyda bir vaqtda bitta botni ishga
> tushirmang — bitta `BOT_TOKEN` bilan faqat bitta bot ishlashi kerak.
> Aks holda `TelegramConflictError` chiqadi va bot javob bermay qoladi.

## Ishga tushirish (lokal)

```bash
pip install -r requirements.txt
BOT_TOKEN=<token> python secure_bot.py
```

`BOT_TOKEN` bo'lmasa bot ataylab to'xtaydi (`BOT_TOKEN topilmadi` xatosi).

## Environment o'zgaruvchilari (Render)

| Key | Majburiy | Izoh |
| --- | --- | --- |
| `BOT_TOKEN` | Ha | Telegram tokeni. Faqat Render Environmentga qo'ying, chatga/GitHubga yubormang |
| `ACCESS_CODE` | Yo'q (standart `2008`) | Botga kirish kodi |
| `ACCESS_HOURS` | Yo'q (standart `2`) | Kod kiritilgandan keyingi faol soat |
| `UPSTASH_REDIS_REST_URL` + `UPSTASH_REDIS_REST_TOKEN` | Yo'q | Ikkalasi birga berilsa, 2 soatlik sessiya restart/deployda ham saqlanadi |

## Render deploy

Servis **Docker** runtime bilan ishlaydi: `Dockerfile` botni
`python secure_bot.py` bilan ishga tushiradi, botning o'zi
`$PORT` (10000) orqali `/health` endpointini beradi.

Deploydan oldin Render dashboardda tekshiring:

1. **Environment** bo'limida `BOT_TOKEN` bor-yo'qligi (yo'q bo'lsa qo'shing).
2. Eski `ticketbot` Render servisi ishlayotgan bo'lsa, uni to'xtating/o'chiring
   (bitta token — bitta bot).
3. **Manual Deploy → Deploy latest commit**.

Logsda shular chiqishi kerak:

```text
SECURE BOT IS RUNNING
ACCESS CODE: 2008
ACCESS HOURS: 2.0
```

## Botdan foydalanish

1. Telegramda `/start` yuboring.
2. Kodni kiriting: `2008` (2 soat faol bo'ladi).
3. Chipta ma'lumotlarini 11 yoki 12 qatorda yuboring — bot PDF tayyorlaydi.

## Testlar

```bash
python -m unittest discover -s tests -v
```
