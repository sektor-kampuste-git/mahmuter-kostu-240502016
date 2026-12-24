"""Konuşma Panosu cümlelerinin okunması."""

import json
import tempfile
import unittest
from pathlib import Path

from core.phrases import DEFAULT_FILE, MAX_BOXES, PERSONAL_FILE, load_topics

DATA = Path(__file__).resolve().parent.parent / "data"


class PhrasesTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.write(DEFAULT_FILE, {"konular": [{"ad": "Hazır", "cumleler": ["Merhaba."]}]})

    def write(self, name, data):
        text = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False)
        (self.folder / name).write_text(text, encoding="utf-8")

    def test_shipped_file_is_complete(self):
        data = json.loads((DATA / DEFAULT_FILE).read_text(encoding="utf-8"))
        self.assertLessEqual(len(data["konular"]), MAX_BOXES)
        for topic in data["konular"]:
            self.assertLessEqual(len(topic["cumleler"]), MAX_BOXES)
            for phrase in topic["cumleler"]:
                self.assertTrue(phrase["kisa"] and phrase["cumle"][-1] in ".?!", phrase)

    def test_personal_file_replaces_the_default(self):
        self.write(PERSONAL_FILE, {"konular": [{"ad": "Benim", "cumleler": [{"kisa": "Çay", "cumle": "Çay ister misin?"}]}]})
        topics, error = load_topics(self.folder)
        self.assertEqual((topics[0].name, topics[0].phrases[0].label, error), ("Benim", "Çay", ""))

    def test_broken_personal_file_falls_back(self):
        self.write(PERSONAL_FILE, "{bozuk")
        topics, error = load_topics(self.folder)
        self.assertEqual(topics[0].name, "Hazır")
        self.assertIn(PERSONAL_FILE, error)

    def test_incomplete_items_are_skipped(self):
        self.write(DEFAULT_FILE, {"konular": [{"ad": "Boş", "cumleler": []}, "yanlış", {"cumleler": ["Adsız."]},
                                              {"ad": "Dolu", "cumleler": [{"kisa": "Yok"}, 5, "Tamam."]}]})
        topics, _ = load_topics(self.folder)
        self.assertEqual([(t.name, [p.text for p in t.phrases]) for t in topics], [("Dolu", ["Tamam."])])

    def test_label_is_made_from_the_sentence(self):
        self.write(DEFAULT_FILE, {"konular": [{"ad": "A", "cumleler": ["Biraz dinlenmek istiyorum.", "Yoruldum."]}]})
        topics, _ = load_topics(self.folder)
        self.assertEqual([p.label for p in topics[0].phrases], ["Biraz dinlenmek…", "Yoruldum"])

    def test_missing_file(self):
        (self.folder / DEFAULT_FILE).unlink()
        topics, error = load_topics(self.folder)
        self.assertEqual(topics, [])
        self.assertTrue(error)


if __name__ == "__main__":
    unittest.main()
