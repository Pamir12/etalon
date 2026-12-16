"""Проверки навыка: python3 -m unittest discover -s tests  (из папки навыка)."""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import ky_text as k  # noqa: E402


class Letters(unittest.TestCase):
    def test_alphabet(self):
        self.assertEqual(len(k.ALPHABET), 36)
        for ch in "ҢӨҮ":
            self.assertIn(ch, k.ALPHABET)

    def test_normalize(self):
        self.assertEqual(k.normalize_chars("квартираӊыз үйдѳ γй Пaмир"), "квартираңыз үйдө үй Памир")
        self.assertEqual(k.normalize_chars("Instagram"), "Instagram")  # латиница без кириллицы не трогается
        self.assertEqual(k.normalize_chars("ғ қ ұ һ і"), "г к у х и")


class Morphology(unittest.TestCase):
    def test_known_and_analyzed(self):
        for w in ["үйлөрүбүздөн", "китептерибизден", "жүрөгүңүздөн", "квартираңызды", "ремонттоого",
                  "барасыңбы", "окуучулардын", "кыргызстандыктар"]:
            self.assertTrue(k.is_known(w), w)

    def test_harmony_violations_not_trusted(self):
        for w in ["уйдо", "журок"]:
            self.assertLess(k.trust_level(w), 2, w)


class Corrections(unittest.TestCase):
    def fix(self, text):
        return k.fix_text(text)[0]

    def test_asr_errors_fixed(self):
        self.assertIn("квартираңыз", self.fix("Сиздин квартираныз даяр"))
        self.assertIn("үйдө", self.fix("Биз уйдо отурабыз"))
        self.assertIn("үчүн", self.fix("Сен учун келдим"))
        self.assertIn("Жүрөгүңүз", self.fix("Жүрөгүңүз менен"))

    def test_context(self):
        self.assertIn("күн", self.fix("Бүгүн кун ысык"))
        self.assertIn("Уй саап", self.fix("Уй саап, сүт алдык"))  # корова — не трогаем

    def test_correct_text_untouched(self):
        good = ("Бүгүн биз сиздин үйүңүздө ремонт жасайбыз. Эң жакшы материалдар менен, "
                "тез жана сапаттуу. Сиз эмне дейсиз? Келиңиз, көрүңүз.")
        self.assertEqual(self.fix(good), good)
        self.assertEqual(k.check_text(good), [])

    def test_names_not_changed(self):
        self.assertEqual(self.fix("Бүгүн Хилз келди"), "Бүгүн Хилз келди")


class Learning(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.old = k.LEARNED
        k.LEARNED = self.tmp
        import learn
        self.learn = learn
        learn.L = self.tmp
        learn.WORDS, learn.FIXES, learn.STEMS, learn.LOG = (self.tmp / n for n in
                                                             ("words.tsv", "fixes.tsv", "stems.tsv", "history.log"))
        k.reload()

    def tearDown(self):
        k.LEARNED = self.old
        k.reload()
        shutil.rmtree(self.tmp)

    def test_fix_and_word(self):
        self.learn.add_fix("ремонт тоо", "ремонттоо")
        self.learn.add_stem("Нурбек", "NP")
        k.reload()
        self.assertIn("ремонттоо", k.fix_text("Биз ремонт тоо жасайбыз")[0])
        self.assertTrue(k.is_known("Нурбекке"))

    def test_real_word_needs_two_corrections(self):
        self.learn.add_fix("уй", "үй")
        k.reload()
        self.assertIn("уй", k.fix_text("Уй саап алдык")[0].lower())
        self.learn.add_fix("уй", "үй")
        k.reload()
        self.assertIn("үй", k.fix_text("Биздин уй чоң")[0])


if __name__ == "__main__":
    unittest.main()
