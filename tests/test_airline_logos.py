import json
import unittest
from pathlib import Path

from PIL import Image

import airline_logos


class AirlineLogoLibraryTests(unittest.TestCase):
    def test_library_counts_manifest_and_png_integrity(self):
        logo_dir = airline_logos.LOGO_DIR
        manifest = json.loads((logo_dir / "manifest.json").read_text(encoding="utf-8"))
        catalog = json.loads((logo_dir / "catalog.json").read_text(encoding="utf-8"))

        self.assertGreaterEqual(manifest["logo_count"], 1114)
        self.assertGreaterEqual(catalog["airline_count"], 1114)
        self.assertEqual(manifest["logo_count"], len(manifest["logos"]))
        self.assertEqual(catalog["airline_count"], len(catalog["airlines"]))

        for code in manifest["logos"]:
            path = logo_dir / f"{code}.png"
            self.assertTrue(path.is_file(), path)
            with Image.open(path) as image:
                self.assertEqual(image.format, "PNG")
                image.verify()

        for record in catalog["airlines"]:
            self.assertIn(record["icao"], manifest["logos"])

    def test_air_astana_and_air_cairo_variants(self):
        cases = [
            ("Air Astana", "", "KZR"),
            ("airastana", "", "KZR"),
            ("Astana Airlines", "", "KZR"),
            ("KC", "", "KZR"),
            ("KZR", "", "KZR"),
            ("KC - Air Astana", "", "KZR"),
            ("Air Astana KC123", "", "KZR"),
            ("Unknown", "KC123", "KZR"),
            ("Unknown", "KZR-123", "KZR"),
            ("Air Cairo", "", "MSC"),
            ("AirCairo", "", "MSC"),
            ("Air Cairo (SM)", "", "MSC"),
            ("SM", "", "MSC"),
            ("MSC", "", "MSC"),
            ("Unknown", "SM456", "MSC"),
            ("Unknown", "MSC 456", "MSC"),
        ]
        for airline, flight_code, expected in cases:
            with self.subTest(airline=airline, flight_code=flight_code):
                record = airline_logos.resolve_airline(airline, flight_code)
                self.assertIsNotNone(record)
                self.assertEqual(record["icao"], expected)
                path = airline_logos.find_airline_logo(airline, flight_code)
                self.assertEqual(path, airline_logos.LOGO_DIR / f"{expected}.png")

    def test_worldwide_names_aliases_diacritics_and_flight_prefixes(self):
        cases = [
            ("Turkish Airlines", "", "THY"),
            ("Unknown", "TK123", "THY"),
            ("Unknown", "THY123", "THY"),
            ("Qatar Airways", "", "QTR"),
            ("Emirates", "", "UAE"),
            ("British Airways", "", "BAW"),
            ("Unknown", "AA123", "AAL"),
            ("Unknown", "AAL123", "AAL"),
            ("Aeromexico", "", "AMX"),
            ("Aeroméxico", "", "AMX"),
            ("SWISS", "", "SWR"),
            ("THAI", "", "THA"),
            ("Air China", "", "CCA"),
            ("FlyArystan", "", "AYN"),
            ("FS", "", "AYN"),
            ("Silk Avia", "", "USA"),
            ("Air Samarkand", "", "UZS"),
            ("Qanot Sharq", "", "QNT"),
            ("Unknown", "HH123", "QNT"),
            ("My Freighter", "", "MFX"),
            ("Somon Air", "", "SMR"),
            ("Tajik Air", "", "TJK"),
            ("SCAT", "", "VSV"),
            ("Qazaq Air", "", "QAZ"),
            ("Riyadh Air", "", "RXI"),
            ("Jet2.com", "", "EXS"),
            ("Av8Jet", "", "AJO"),
            ("AV8 Helicopters", "", "AVK"),
            ("USA3000 Airlines", "", "GWY"),
            ("748 Air Services", "", "IHO"),
            ("Fly 7", "", "FSF"),
        ]
        for airline, flight_code, expected in cases:
            with self.subTest(airline=airline, flight_code=flight_code):
                record = airline_logos.resolve_airline(airline, flight_code)
                self.assertIsNotNone(record)
                self.assertEqual(record["icao"], expected)
                self.assertTrue(airline_logos.find_airline_logo(airline, flight_code))

    def test_shared_icao_codes_keep_main_current_brand(self):
        for name in (
            "Turkish Airlines",
            "Alaska Airlines",
            "Pacific Airlines",
            "Qatar Airways",
            "Etihad Airways",
            "Air India",
        ):
            with self.subTest(name=name):
                self.assertEqual(airline_logos.resolve_airline(name)["name"], name)

    def test_explicit_name_wins_and_unknown_or_ambiguous_input_is_not_guessed(self):
        self.assertEqual(
            airline_logos.resolve_airline("Air Cairo", "KC123")["icao"], "MSC"
        )
        self.assertIsNone(airline_logos.find_airline_logo("Totally Unknown", "ZZ999"))
        self.assertIsNone(airline_logos.resolve_airline("China"))
        self.assertIsNone(airline_logos.find_airline_logo("../../etc/passwd"))

    def test_every_bundled_icao_code_opens_its_own_logo(self):
        logo_dir = airline_logos.LOGO_DIR
        manifest = json.loads((logo_dir / "manifest.json").read_text(encoding="utf-8"))
        for code in manifest["logos"]:
            with self.subTest(code=code):
                self.assertEqual(
                    airline_logos.find_airline_logo(code),
                    logo_dir / f"{code}.png",
                )

        # Full brand names still resolve normally; only bare codes/flights
        # select the code-only ITM.png and UNI.png assets.
        for code in ("ITM", "UNI"):
            self.assertEqual(
                airline_logos.find_airline_logo(f"{code}123"),
                logo_dir / f"{code}.png",
            )
        self.assertEqual(
            airline_logos.find_airline_logo("Air ITM"), logo_dir / "MQT.png"
        )
        self.assertEqual(
            airline_logos.find_airline_logo("UNI Air"), logo_dir / "UIA.png"
        )

    def test_dedicated_requested_logo_files_match_library(self):
        root = airline_logos.BASE_DIR
        self.assertEqual(
            (root / "airastana.png").read_bytes(),
            (airline_logos.LOGO_DIR / "KZR.png").read_bytes(),
        )
        self.assertEqual(
            (root / "aircairo.png").read_bytes(),
            (airline_logos.LOGO_DIR / "MSC.png").read_bytes(),
        )


if __name__ == "__main__":
    unittest.main()
