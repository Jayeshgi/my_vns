import unittest

from recognize import Line, candidates, plate_text, summarize


class PlateRecognitionTests(unittest.TestCase):
    def test_normalizes_supported_formats_and_repairs_o_in_numeric_fields(self):
        for raw, expected in (
            ("mh-05 az 1234", "MH05 AZ 1234"),
            ("MH०५ AZ १२०४", "MH05 AZ 1204"),
            ("MHo५ OZ १२३४", "MH05 OZ 1234"),
            ("24 BH 0123 A", "24 BH 0123 A"),
            ("MHOS AZ I234", None),
            ("MH05 AZ 123", None),
            ("एमएच०५ एझेड १२३४", None),
            ("CALL MH05 AZ 1234", None),
        ):
            with self.subTest(raw=raw):
                self.assertEqual(plate_text(raw), expected)

    def test_joins_nearby_rows_but_ignores_distant_text(self):
        top = Line("MH05 AZ", 0.97, (50, 20, 180, 48))
        bottom = Line("1234", 0.91, (75, 52, 155, 80))
        distant = Line("5678", 0.99, (75, 160, 155, 185))
        self.assertEqual(candidates([bottom, distant, top]), {"MH05 AZ 1234": 0.91})

    def test_joins_three_fragments_on_one_row(self):
        fragments = [
            Line("MH05", 0.96, (10, 20, 100, 60)),
            Line("AZ", 0.93, (110, 20, 160, 60)),
            Line("1234", 0.97, (170, 20, 267, 60)),
        ]
        self.assertEqual(candidates(fragments), {"MH05 AZ 1234": 0.93})

    def test_leaves_ambiguous_or_low_confidence_plates_unselected(self):
        plate = "MH05 AZ 1234"
        self.assertEqual(summarize({}, 0.75)["status"], "no_match")
        self.assertEqual(summarize({plate: 0.74}, 0.75)["status"], "low_confidence")
        self.assertEqual(summarize({plate: 0.95}, 0.75)["plate"], plate)
        result = summarize({plate: 0.95, "MH05 AZ 1284": 0.92}, 0.75)
        self.assertEqual((result["status"], result["plate"]), ("ambiguous", None))


if __name__ == "__main__":
    unittest.main()
