#!/usr/bin/env python3
"""Собирает словари навыка из открытых источников.

  python3 build_data.py ПАПКА_С_ИСТОЧНИКАМИ

В папке должны лежать клоны (git clone --depth 1):
  apertium-kir                        github.com/apertium/apertium-kir            GPL-3.0
  MasterAlish_kyrgyz_tili             github.com/MasterAlish/kyrgyz_tili          GPL-3.0
      karasaev.json — орфографический словарь Карасаева,
      tushundurmo.sql — «Кыргыз тилинин түшүндүрмө сөздүгү» (1969),
      db.sqlite3 — основы с частями речи, karasaev_word_forms.xlsx — словоформы
  text-analytics-kyrgyz-keyboard      github.com/kyrgyz-nlp/text-analytics-kyrgyz-keyboard (частоты)
  Akyl-AI_KyrgyzNER                   github.com/Akyl-AI/KyrgyzNER                MIT (тексты новостей)
  unimorph_kir                        github.com/unimorph/kir                     (спряжения глаголов)
  cv/ky_sentences.txt                 Common Voice sentence-collector (CC0)

Результат в data/:
  lexicon.tsv    основа <TAB> часть речи <TAB> источники
  wordforms.tsv  словоформа <TAB> частота (корпус + тексты словарей)
  orthography.txt  слова, подтверждённые орфографическим/толковым словарём
"""
import csv
import html
import json
import re
import sqlite3
import sys
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
sys.path.insert(0, str(Path(__file__).resolve().parent))
from ky_text import normalize_chars  # noqa: E402

WORD = re.compile(r"[а-яёңөү]+(?:-[а-яёңөү]+)*")
KY_OK = re.compile(r"^[а-яёңөү]+(?:-[а-яёңөү]+)*$")
DB_TYPES = {1: "N", 2: "A", 3: "NUM", 4: "PRN", 5: "V", 6: "ADV", 7: "PRED", 8: "ADV", 9: "CNJ", 10: "N"}
APERTIUM_SECTIONS = {
    "Nouns": "N", "Verbs": "V", "Adjectives": "A", "Adverbs": "ADV", "ProperNouns": "NP",
    "Abbreviations": "ABBR", "Conjunctions": "CNJ", "Determiners": "DET", "Numerals": "NUM",
    "Pronouns": "PRN", "Postpositions": "POST", "Interjections": "IJ", "Postadverbs": "PART", "Copula": "COP",
}


def words_in(text: str):
    text = normalize_chars(html.unescape(re.sub(r"<[^>]+>", " ", text))).lower()
    return WORD.findall(text)


class Builder:
    def __init__(self):
        self.lex = {}                       # основа -> часть речи
        self.src = defaultdict(set)         # основа -> источники
        self.freq = Counter()               # словоформа -> частота
        self.ortho = set()                  # подтверждено словарём

    def stem(self, w, pos, source, proper=False):
        w = normalize_chars(w.strip().strip("-"))
        if not proper:
            w = w.lower()
        for part in w.split():               # «аба ырайы» -> аба, ырайы
            p = part.strip("-.,")
            if len(p) < 1 or not KY_OK.match(p.lower()):
                continue
            if self.lex.get(p, "X") == "X":   # точная часть речи важнее «X»
                self.lex[p] = pos
            self.src[p].add(source)

    # --- источники -------------------------------------------------------
    def apertium(self, path: Path):
        entry = re.compile(r"^\s*([^!;\s][^;!]*?)\s+[A-Za-z0-9\-_]+\s*;")
        section = None
        for line in path.read_text(encoding="utf8").splitlines():
            m = re.match(r"^LEXICON\s+(\S+)", line)
            if m:
                section = APERTIUM_SECTIONS.get(m.group(1))
                continue
            m = entry.match(line) if section else None
            if not m:
                continue
            upper, _, lower = m.group(1).partition(":")
            for side in (upper.split("%<")[0], lower or upper):
                side = re.sub(r"%<[^>]*%>|%\{[^}]*%\}", "", side).replace("%", "").strip()
                if side:
                    self.stem(side, section, "apertium", proper=section in ("NP", "ABBR"))

    def karasaev(self, path: Path):
        for e in json.loads(path.read_text(encoding="utf8")):
            self.stem(e["word"], "X", "karasaev")
            text = re.sub(r"\([^)]*\)", " ", e.get("ftext", ""))  # пометы (сүйл.), (диал.) убираем
            for w in words_in(text):
                self.ortho.add(w)
                self.freq[w] += 1
            for w in words_in(e["word"]):
                self.ortho.add(w)

    def tushundurmo(self, path: Path):
        sql = path.read_text(encoding="utf8")
        rows = re.findall(r"\((\d+),\s*'((?:[^'\\]|\\.)*)',\s*'((?:[^'\\]|\\.)*)'\)", sql)
        for _, word, expl in rows:
            word = word.replace("\\'", "'")
            pos = "X"
            m = re.match(r"\s*<i>\s*([^<]+?)\.\s*</i>", expl)
            if m:
                pos = {"зат": "N", "этиш": "V", "сын": "A", "тактооч": "ADV", "сан": "NUM",
                       "ат атооч": "PRN", "жандооч": "POST", "байламта": "CNJ", "сырдык": "IJ",
                       "бөлүкчө": "PART"}.get(m.group(1).strip(), "X")
            self.stem(word, pos, "tushundurmo")
            for w in words_in(word):
                self.ortho.add(w)
            for w in words_in(expl.replace("\\'", "'")):  # тексты определений — живые словоформы
                self.freq[w] += 1

    def kyrgyz_tili_db(self, path: Path):
        con = sqlite3.connect(str(path))
        for word, alt, typ in con.execute("select word, alt, type from word"):
            pos = DB_TYPES.get(typ, "X")
            self.stem(word, pos, "kyrgyz_tili")
            if alt:
                for w in words_in(alt):
                    self.freq[w] += 1
                    self.ortho.add(w)

    def xlsx_forms(self, path: Path):
        z = zipfile.ZipFile(path)
        ss = z.read("xl/sharedStrings.xml").decode("utf8")
        for t in re.findall(r"<t[^>]*>([^<]*)</t>", ss):
            for w in words_in(t):
                self.freq[w] += 1

    def corpus_freq(self, path: Path):
        with path.open(encoding="utf8") as f:
            for r in csv.reader(f, delimiter="\t"):
                if len(r) >= 3 and r[2].isdigit():
                    if int(r[2]) >= 2:
                        self.freq[r[1]] += int(r[2])

    def texts(self, path: Path, jsonl_field=None):
        for line in path.read_text(encoding="utf8").splitlines():
            if jsonl_field:
                try:
                    line = json.loads(line).get(jsonl_field, "")
                except Exception:
                    continue
                if isinstance(line, list):
                    line = " ".join(map(str, line))
            for w in words_in(line):
                self.freq[w] += 1

    def unimorph(self, path: Path):
        for line in path.read_text(encoding="utf8").splitlines():
            parts = line.split("\t")
            if len(parts) >= 2:
                self.stem(parts[0], "N", "unimorph")  # лемма — имя действия (-уу/-оо)
                for w in words_in(parts[1]):
                    self.freq[w] += 1
                    self.ortho.add(w)

    # --- запись ----------------------------------------------------------
    def write(self):
        DATA.mkdir(exist_ok=True)
        with (DATA / "lexicon.tsv").open("w", encoding="utf8") as f:
            f.write("# основа\tчасть речи\tисточники. Собрано tools/build_data.py\n")
            for w in sorted(self.lex, key=str.lower):
                f.write(f"{w}\t{self.lex[w]}\t{','.join(sorted(self.src[w]))}\n")
        # словоформы из словарей без частоты получают 2, чтобы считаться известными
        for w in self.ortho:
            self.freq[w] = max(self.freq[w], 2)
        with (DATA / "wordforms.tsv").open("w", encoding="utf8") as f:
            f.write("# словоформа\tчастота. Корпус kyrgyz-nlp + словари + тексты. Собрано tools/build_data.py\n")
            for w, c in sorted(self.freq.items(), key=lambda x: (-x[1], x[0])):
                if KY_OK.match(w):
                    f.write(f"{w}\t{c}\n")
        (DATA / "orthography.txt").write_text(
            "# слова, подтверждённые орфографическим (Карасаев) и толковым словарём\n"
            + "\n".join(sorted(w for w in self.ortho if KY_OK.match(w))) + "\n", encoding="utf8")
        print(f"основ: {len(self.lex)}, словоформ: {len(self.freq)}, по словарю: {len(self.ortho)}")


def main(src: str):
    s = Path(src)
    b = Builder()
    steps = [
        ("apertium-kir/apertium-kir.kir.lexc", b.apertium),
        ("MasterAlish_kyrgyz_tili/dictionaries/karasaev.json", b.karasaev),
        ("MasterAlish_kyrgyz_tili/dictionaries/tushundurmo.sql", b.tushundurmo),
        ("MasterAlish_kyrgyz_tili/db.sqlite3", b.kyrgyz_tili_db),
        ("MasterAlish_kyrgyz_tili/dictionaries/karasaev_word_forms.xlsx", b.xlsx_forms),
        ("text-analytics-kyrgyz-keyboard/word_freq.tsv", b.corpus_freq),
        ("unimorph_kir/kir", b.unimorph),
        ("cv/ky_sentences.txt", b.texts),
    ]
    for rel, fn in steps:
        p = s / rel
        if p.exists():
            before = (len(b.lex), len(b.freq))
            fn(p)
            print(f"  {rel}: +{len(b.lex) - before[0]} основ, +{len(b.freq) - before[1]} словоформ")
        else:
            print(f"  пропущено (нет файла): {rel}")
    for p in sorted((s / "Akyl-AI_KyrgyzNER" / "data").glob("*.txt")):
        before = len(b.freq)
        b.texts(p)  # формат CoNLL: слово в первой колонке
        print(f"  {p.name}: +{len(b.freq) - before} словоформ")
    b.write()


if __name__ == "__main__":
    main(sys.argv[1])
