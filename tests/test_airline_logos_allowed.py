import os
import unittest

os.environ.setdefault("BOT_TOKEN", "123456789:" + "A" * 35)
os.environ.setdefault("PORT", "0")
os.environ.setdefault("ACCESS_CODE", "test")
os.environ.setdefault("LICENSE_EXPIRES_AT", "2027-01-14")

import main  # noqa: E402

# Faqat shu 13 aviakompaniyaning logosi qolishi kerak.
EXPECTED = {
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


class AllowedAirlineLogosTests(unittest.TestCase):
    def test_only_listed_airlines_have_logos(self):
        self.assertEqual(main.LOGO_FILES, EXPECTED)
        for relative in EXPECTED.values():
            self.assertTrue((main.BASE_DIR / relative).is_file(), relative)

    def test_unlisted_airlines_have_no_logo(self):
        for name in ("Lufthansa", "Air Astana", "KLM", "Aeroflot"):
            self.assertIsNone(main.find_local_logo(name), name)

    def test_no_other_logo_files_in_repo(self):
        repo_pngs = {
            path.relative_to(main.BASE_DIR).as_posix()
            for path in main.BASE_DIR.rglob("*.png")
            if not path.name.endswith("_clean.png")
        }
        self.assertEqual(repo_pngs, set(EXPECTED.values()))


if __name__ == "__main__":
    unittest.main()
