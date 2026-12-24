import os

from flask import Flask, jsonify

app = Flask(__name__)


@app.get("/")
def index():
    return """<!doctype html>
<html lang="uz">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Avia Ticket Client</title>
</head>
<body>
  <h1>Avia Ticket Client</h1>
  <p>Xizmat muvaffaqiyatli ishga tushdi.</p>
  <p>Holatni tekshirish: <a href="/health">/health</a></p>
</body>
</html>"""


@app.get("/health")
def health():
    return jsonify(status="ok", service="avia-tiket-kilent")


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "10000"))
    app.run(host="0.0.0.0", port=port)
