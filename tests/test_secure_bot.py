import asyncio
import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pymupdf


os.environ["BOT_TOKEN"] = "123456789:" + "A" * 35
os.environ["PORT"] = "0"
os.environ.pop("ACCESS_CODE", None)
os.environ.pop("ACCESS_HOURS", None)
os.environ.pop("UPSTASH_REDIS_REST_URL", None)
os.environ.pop("UPSTASH_REDIS_REST_TOKEN", None)

import main as pdfapp  # noqa: E402
import secure_bot  # noqa: E402

DEFAULT_ACCESS_CODE = secure_bot.ACCESS_CODE
DEFAULT_ACCESS_HOURS = secure_bot.ACCESS_HOURS

EXPECTED_START_MESSAGE = "🔐 Botga kirish uchun kodni kiriting."
EXPECTED_LOGIN_MESSAGE = (
    "✅ Muvaffaqiyatli kirdingiz!\n\n"
    "Bot 2 soat faol.\n"
    "Endi ma'lumot yuborishingiz mumkin.\n\n"
    "Muddat tugagach yana kod kiriting."
)


class FakeMessage:
    def __init__(self, text, user_id=1001):
        self.text = text
        self.from_user = SimpleNamespace(id=user_id)
        self.answers = []
        self.documents = []

    async def answer(self, text):
        self.answers.append(text)

    async def answer_document(self, document, caption=None):
        self.documents.append((document, caption))


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


def run_async(awaitable):
    return asyncio.run(awaitable)


class SecureSessionTests(unittest.TestCase):
    def setUp(self):
        secure_bot.SESSIONS.clear()
        secure_bot.ACCESS_CODE = "2008"
        secure_bot.ACCESS_HOURS = 2.0
        secure_bot.UPSTASH_URL = ""
        secure_bot.UPSTASH_TOKEN = ""

    def test_start_prompt_does_not_expose_access_code(self):
        message = FakeMessage("/start")
        run_async(secure_bot.start(message))
        self.assertEqual(message.answers, [EXPECTED_START_MESSAGE])
        self.assertNotIn(secure_bot.ACCESS_CODE, message.answers[0])

    def test_login_message_is_exact_and_session_last_two_hours(self):
        message = FakeMessage("2008")
        before = datetime.now(timezone.utc)
        run_async(secure_bot.handle_text(message))
        after = datetime.now(timezone.utc)

        self.assertEqual(message.answers, [EXPECTED_LOGIN_MESSAGE])
        self.assertNotIn("2008", message.answers[0])
        self.assertTrue(secure_bot.session_active(1001))
        expiry = secure_bot.SESSIONS[1001]
        self.assertGreaterEqual(expiry, before + timedelta(hours=2))
        self.assertLessEqual(expiry, after + timedelta(hours=2))

    def test_entering_code_restarts_existing_session(self):
        user_id = 1001
        secure_bot.SESSIONS[user_id] = datetime.now(timezone.utc) + timedelta(minutes=5)
        old_expiry = secure_bot.SESSIONS[user_id]
        run_async(secure_bot.handle_text(FakeMessage("2008", user_id)))
        self.assertGreater(secure_bot.SESSIONS[user_id], old_expiry + timedelta(hours=1))

    def test_expired_session_is_removed_and_requires_code(self):
        user_id = 1001
        secure_bot.SESSIONS[user_id] = datetime.now(timezone.utc) - timedelta(seconds=1)
        message = FakeMessage("not a code", user_id)
        with patch.object(secure_bot.pdfapp, "build_pdf") as build_pdf:
            run_async(secure_bot.handle_text(message))
        self.assertEqual(message.answers, ["🔐 Avval kodni kiriting."])
        self.assertNotIn(user_id, secure_bot.SESSIONS)
        build_pdf.assert_not_called()

    def test_old_2009_code_is_not_accepted(self):
        message = FakeMessage("2009")
        run_async(secure_bot.handle_text(message))
        self.assertEqual(message.answers, ["🔐 Avval kodni kiriting."])
        self.assertFalse(secure_bot.session_active(1001))

    def test_unauthorized_ticket_data_does_not_generate_pdf(self):
        message = FakeMessage("11 lines\n" * 11, user_id=2002)
        with patch.object(secure_bot.pdfapp, "build_pdf") as build_pdf:
            run_async(secure_bot.handle_text(message))
        self.assertEqual(message.answers, ["🔐 Avval kodni kiriting."])
        build_pdf.assert_not_called()

    def test_upstash_session_survives_restart_until_original_expiry(self):
        user_id = 4040
        remote = {}
        calls = []
        secure_bot.UPSTASH_URL = "https://sessions.example.upstash.io"
        secure_bot.UPSTASH_TOKEN = "test-secret-token"

        def fake_post(url, headers, json, timeout):
            self.assertEqual(url, secure_bot.UPSTASH_URL)
            self.assertEqual(
                headers, {"Authorization": "Bearer test-secret-token"}
            )
            self.assertEqual(timeout, 5)
            calls.append(json)
            if json[0] == "SET":
                self.assertEqual(json[3], "EX")
                remote[json[1]] = (json[2], int(json[4]))
                return FakeResponse({"result": "OK"})
            if json[0] == "GET":
                item = remote.get(json[1])
                return FakeResponse({"result": item[0] if item else None})
            raise AssertionError(json)

        with patch.object(secure_bot.requests, "post", side_effect=fake_post):
            login = FakeMessage("2008", user_id)
            run_async(secure_bot.handle_text(login))
            self.assertEqual(login.answers, [EXPECTED_LOGIN_MESSAGE])
            original_expiry = secure_bot.SESSIONS[user_id]
            key = secure_bot._session_key(user_id)
            self.assertEqual(remote[key][1], 7200)

            # Simulate a Render restart/deploy: local RAM is empty, Upstash is not.
            secure_bot.SESSIONS.clear()
            start = FakeMessage("/start", user_id)
            run_async(secure_bot.start(start))

        self.assertEqual(
            start.answers,
            [
                "✅ Siz allaqachon tizimga kirgansiz.\n\n"
                "Endi 11 qator ma'lumot yuboring."
            ],
        )
        self.assertEqual(secure_bot.SESSIONS[user_id], original_expiry)
        self.assertEqual([call[0] for call in calls], ["SET", "GET"])
        self.assertNotIn("test-secret-token", key)

        # Normal messages use the in-memory cache and do not spend REST calls.
        with patch.object(secure_bot.requests, "post") as post:
            self.assertTrue(secure_bot.session_active(user_id))
            post.assert_not_called()

    def test_upstash_expired_session_still_requires_code(self):
        user_id = 5050
        secure_bot.UPSTASH_URL = "https://sessions.example.upstash.io"
        secure_bot.UPSTASH_TOKEN = "test-secret-token"
        expired = datetime.now(timezone.utc) - timedelta(seconds=1)

        def fake_post(url, headers, json, timeout):
            if json[0] == "GET":
                return FakeResponse({"result": str(expired.timestamp())})
            raise AssertionError(json)

        with patch.object(secure_bot.requests, "post", side_effect=fake_post):
            self.assertFalse(secure_bot.session_active(user_id))
            message = FakeMessage("/start", user_id)
            run_async(secure_bot.start(message))

        self.assertEqual(message.answers, [EXPECTED_START_MESSAGE])
        self.assertNotIn(user_id, secure_bot.SESSIONS)

    def test_worker_starts_secure_bot_with_matching_default_code(self):
        procfile = (Path(pdfapp.BASE_DIR) / "Procfile.txt").read_text().strip()
        self.assertEqual(procfile, "worker: python secure_bot.py")
        self.assertEqual(DEFAULT_ACCESS_CODE, "2008")
        self.assertEqual(DEFAULT_ACCESS_HOURS, 2.0)


class PdfLogoIntegrationTests(unittest.TestCase):
    def make_data(self, airline, flight_code):
        return pdfapp.build_data(
            [
                "Test Passenger",
                "MR",
                airline,
                flight_code,
                "TAS Tashkent",
                "NQZ Astana",
                "09:15 23.09.2027",
                "11:05 23.09.2027",
                "ECONOM",
                "30 kg",
                "23.09.2027",
            ]
        )

    def assert_pdf_has_logo_not_text_fallback(self, airline, flight_code):
        data = self.make_data(airline, flight_code)
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "ticket.pdf"
            pdfapp.build_pdf(data, output)
            self.assertTrue(output.is_file())
            with pymupdf.open(output) as document:
                self.assertEqual(len(document), 1)
                text = document[0].get_text()
                self.assertIn("Test Passenger", text)
                self.assertIn(flight_code, text)
                self.assertNotIn(airline.upper(), text.upper())

    def test_existing_logos_keep_priority(self):
        self.assertEqual(
            pdfapp.get_logo("Uzbekistan Airways"), pdfapp.BASE_DIR / "uzairways.png"
        )
        self.assertEqual(pdfapp.get_logo("Fly Khiva"), pdfapp.BASE_DIR / "flykhiva.png")
        self.assertEqual(pdfapp.get_logo("2U"), pdfapp.BASE_DIR / "flykhiva.png")

    def test_requested_and_global_logo_resolution(self):
        self.assertEqual(
            pdfapp.get_logo("Air Astana"), pdfapp.BASE_DIR / "airastana.png"
        )
        self.assertEqual(pdfapp.get_logo("KC"), pdfapp.BASE_DIR / "airastana.png")
        self.assertEqual(
            pdfapp.get_logo("Air Cairo"), pdfapp.BASE_DIR / "aircairo.png"
        )
        self.assertEqual(pdfapp.get_logo("SM"), pdfapp.BASE_DIR / "aircairo.png")
        self.assertEqual(
            pdfapp.get_logo("Turkish Airlines", "TK123"),
            pdfapp.BASE_DIR / "airline_logos" / "THY.png",
        )
        self.assertEqual(
            pdfapp.get_logo("Unknown", "MSC456"),
            pdfapp.BASE_DIR / "airline_logos" / "MSC.png",
        )

    def test_pdf_generation_with_astana_cairo_global_and_existing_logos(self):
        for airline, flight_code in (
            ("Air Astana", "KC123"),
            ("Air Cairo", "SM456"),
            ("Turkish Airlines", "TK789"),
            ("Uzbekistan Airways", "HY341"),
            ("Fly Khiva", "2U101"),
        ):
            with self.subTest(airline=airline):
                self.assert_pdf_has_logo_not_text_fallback(airline, flight_code)

    def test_unknown_airline_still_uses_original_text_fallback(self):
        data = self.make_data("Unknown Airline", "ZZ000")
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "ticket.pdf"
            pdfapp.build_pdf(data, output)
            with pymupdf.open(output) as document:
                self.assertIn("UNKNOWN AIRLINE", document[0].get_text().upper())


if __name__ == "__main__":
    unittest.main()
