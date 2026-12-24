# avia-tiket-kilent

Avia chiptalar uchun klient xizmati (hozircha minimal ishlaydigan skelet).

## Ishga tushirish (lokal)

```bash
pip install -r requirements.txt
python app.py
# http://localhost:10000
# http://localhost:10000/health
```

## Docker

```bash
docker build -t avia-tiket-kilent .
docker run --rm -p 10000:10000 -e PORT=10000 avia-tiket-kilent
```

## Render deploy

Render'da servis **Docker** runtime bilan yaratilgan bo'lishi kerak.
Build uchun repo ildizidagi `Dockerfile` ishlatiladi, ilova Render
beradigan `$PORT` (odatda 10000) orqali `0.0.0.0` da tinglaydi.

`render.yaml` tayyor Blueprint sifatida shu sozlamalarni o'z ichiga oladi:
Dockerfile yo'li, `starter` (pullik) tarif va `/health` health-check.
