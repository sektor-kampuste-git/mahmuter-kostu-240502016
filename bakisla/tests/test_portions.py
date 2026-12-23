"""Porsiyon hesabı."""

import unittest

from core.portions import format_amount, scale_amount


class PortionsTest(unittest.TestCase):
    def test_scaling(self):
        cases = [
            ("2 yemek kaşığı tereyağı", 1.5, "3 yemek kaşığı tereyağı"),
            ("1 su bardağı kırmızı mercimek", 1.5, "1½ su bardağı kırmızı mercimek"),
            ("1/2 çay bardağı süt", 3, "1½ çay bardağı süt"),
            ("1 1/2 su bardağı un", 2, "3 su bardağı un"),
            ("1½ su bardağı un", 0.5, "¾ su bardağı un"),
            ("2-3 diş sarımsak", 2, "4-6 diş sarımsak"),
            ("2,5 dl süt", 2, "5 dl süt"),
            ("Yarım limon", 2, "1 limon"),
            ("4 kişilik", 0.5, "2 kişilik"),
            ("Tuz, karabiber, kimyon", 2, "Tuz, karabiber, kimyon"),
            ("Servis için limon", 2, "Servis için limon"),
            ("", 2, ""),
        ]
        for text, factor, expected in cases:
            with self.subTest(text=text):
                self.assertEqual(scale_amount(text, factor), expected)

    def test_scale_one_keeps_text(self):
        self.assertEqual(scale_amount("1/2 limon", 1.0), "1/2 limon")

    def test_format(self):
        self.assertEqual([format_amount(v) for v in (3.0, 0.5, 1 / 3, 2.75, 0.4)], ["3", "½", "⅓", "2¾", "0,4"])


if __name__ == "__main__":
    unittest.main()
