#!/usr/bin/env python3
"""Собирает словари навыка из открытых источников (см. README.md, раздел «Источники»).

  python3 build_data.py ПАПКА_С_ИСТОЧНИКАМИ [--holdout ted]

Три уровня доверия:
  A. Словари (Карасаев, толковый, kyrgyz_tili, Apertium, UD-леммы, WikiPron, имена) —
     слово точно существует -> data/orthography.txt и основы в data/lexicon.tsv.
  B. Отредактированные тексты (Википедия, Библия, тафсир, новости, TED, фольклор, UD, корпус) —
     реальные частоты и контекст (пары соседних слов) -> data/wordforms.tsv.gz, data/context.tsv.gz.
  C. Веб-списки слов (Tesseract, FineWeb-2, heliport) — только подтверждение: слово из одного
     такого списка без других источников в словарь не попадает (там много опечаток).
"""
from __future__ import annotations

import csv
import gzip
import html
import json
import re
import sqlite3
import struct
import sys
import zipfile
from collections import Counter, defaultdict
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
sys.path.insert(0, str(Path(__file__).resolve().parent))
import ky_text  # noqa: E402

normalize_chars = ky_text.normalize_chars
WORD = re.compile(r"[а-яёңөү]+(?:-[а-яёңөү]+)*")
KY_OK = re.compile(r"^[а-яёңөү]+(?:-[а-яёңөү]+)*$")
RU_ONLY = re.compile(r"[щъ]|ь[^ея]|^[ыь]")  # сильные признаки русского/мусора
DB_TYPES = {1: "N", 2: "A", 3: "NUM", 4: "PRN", 5: "V", 6: "ADV", 7: "PRED", 8: "ADV", 9: "CNJ", 10: "N"}
UPOS = {"NOUN": "N", "VERB": "V", "ADJ": "A", "ADV": "ADV", "PROPN": "NP", "PRON": "PRN", "NUM": "NUM",
        "ADP": "POST", "CCONJ": "CNJ", "SCONJ": "CNJ", "PART": "PART", "INTJ": "IJ", "DET": "DET", "AUX": "V"}
APERTIUM_SECTIONS = {
    "Nouns": "N", "Verbs": "V", "Adjectives": "A", "Adverbs": "ADV", "ProperNouns": "NP",
    "Abbreviations": "ABBR", "Conjunctions": "CNJ", "Determiners": "DET", "Numerals": "NUM",
    "Pronouns": "PRN", "Postpositions": "POST", "Interjections": "IJ", "Postadverbs": "PART", "Copula": "COP",
}


def clean(text: str) -> str:
    return normalize_chars(html.unescape(re.sub(r"<[^>]+>", " ", text)))


def words_in(text: str):
    return WORD.findall(clean(text).lower())


class Builder:
    def __init__(self):
        self.lex = {}
        self.src = defaultdict(set)
        self.ortho = set()          # уровень A
        self.freq = Counter()       # уровень B (реальные употребления)
        self.web = Counter()        # уровень C (в скольких веб-списках есть, с весом по рангу)
        self.texts = []             # (имя, функция -> строки) для второго прохода (контекст)
        self.stats = []

    # ---------------------------------------------------------- уровень A
    def stem(self, w, pos, source, proper=False):
        w = normalize_chars(w.strip().strip("-"))
        if not proper:
            w = w.lower()
        for part in w.split():
            p = part.strip("-.,«»\"'")
            if not p or not KY_OK.match(p.lower()):
                continue
            if self.lex.get(p, "X") == "X":
                self.lex[p] = pos
            self.src[p].add(source)
            self.ortho.add(p.lower())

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
            for w in words_in(re.sub(r"\([^)]*\)", " ", e.get("ftext", ""))):
                self.ortho.add(w)

    def tushundurmo(self, path: Path):
        sql = path.read_text(encoding="utf8")
        rows = re.findall(r"\((\d+),\s*'((?:[^'\\]|\\.)*)',\s*'((?:[^'\\]|\\.)*)'\)", sql)
        pos_map = {"зат": "N", "этиш": "V", "сын": "A", "тактооч": "ADV", "сан": "NUM", "ат атооч": "PRN",
                   "жандооч": "POST", "байламта": "CNJ", "сырдык": "IJ", "бөлүкчө": "PART"}
        defs = []
        for _, word, expl in rows:
            m = re.match(r"\s*<i>\s*([^<]+?)\.\s*</i>", expl)
            self.stem(word.replace("\\'", "'"), pos_map.get(m.group(1).strip(), "X") if m else "X", "tushundurmo")
            defs.append(expl.replace("\\'", "'"))
        self.add_text("tushundurmo-defs", lambda: iter(defs))

    def kyrgyz_tili_db(self, path: Path):
        con = sqlite3.connect(str(path))
        for word, alt, typ in con.execute("select word, alt, type from word"):
            self.stem(word, DB_TYPES.get(typ, "X"), "kyrgyz_tili")
            for w in words_in(alt or ""):
                self.ortho.add(w)

    def xlsx_forms(self, path: Path):
        ss = zipfile.ZipFile(path).read("xl/sharedStrings.xml").decode("utf8")
        for t in re.findall(r"<t[^>]*>([^<]*)</t>", ss):
            for w in words_in(t):
                self.ortho.add(w)

    def unimorph(self, path: Path):
        for line in path.read_text(encoding="utf8").splitlines():
            parts = line.split("\t")
            if len(parts) >= 2:
                self.stem(parts[0], "N", "unimorph")
                for w in words_in(parts[1]):
                    self.ortho.add(w)

    def names(self, path: Path):
        with path.open(encoding="utf8") as f:
            for r in csv.reader(f):
                for x in r[:2]:
                    x = normalize_chars(x.strip())
                    if x and KY_OK.match(x.lower()):
                        self.stem(x[:1].upper() + x[1:].lower(), "NP", "names", proper=True)

    def wikipron(self, path: Path):
        for line in path.read_text(encoding="utf8").splitlines():
            w = line.split("\t")[0]
            self.stem(w, "NP" if w[:1].isupper() else "X", "wikipron", proper=w[:1].isupper())

    def conllu(self, path: Path):
        sents = []
        for line in path.read_text(encoding="utf8").splitlines():
            if line.startswith("# text = "):
                sents.append(line[9:])
            elif line and line[0].isdigit():
                c = line.split("\t")
                if len(c) > 3 and "-" not in c[0]:
                    self.stem(c[2], UPOS.get(c[3], "X"), "ud", proper=c[3] == "PROPN")
                    for w in words_in(c[1]):
                        self.ortho.add(w)
        self.add_text(path.name, lambda s=sents: iter(s))

    # ---------------------------------------------------------- уровень B
    def add_text(self, name, gen):
        n = 0
        for line in gen():
            ws = words_in(line)
            self.freq.update(ws)
            n += len(ws)
        self.texts.append((name, gen))
        self.stats.append((name, n))

    def corpus_freq(self, path: Path):
        with path.open(encoding="utf8") as f:
            for r in csv.reader(f, delimiter="\t"):
                if len(r) >= 3 and r[2].isdigit() and int(r[2]) >= 2:
                    self.freq[normalize_chars(r[1])] += int(r[2])

    @staticmethod
    def tfrecord_lines(path: Path):
        with path.open("rb") as f:
            while True:
                h = f.read(12)
                if len(h) < 12:
                    return
                n = struct.unpack("<Q", h[:8])[0]
                data = f.read(n)
                f.read(4)
                text = data.decode("utf8", "ignore")
                text = re.sub(r"\b(thumb|Category|Категория|File|Файл|right|left)\b[^ ]*", " ", text)
                for para in text.split("\n"):
                    yield para

    # ---------------------------------------------------------- уровень C
    def wordlist(self, path: Path, top_weight=True):
        lines = path.read_text(encoding="utf8", errors="ignore").splitlines()
        for rank, line in enumerate(lines):
            for w in words_in(line.split("\t")[0]):
                self.web[w] += 3 if (top_weight and rank < 50_000) else 2 if rank < 200_000 else 1

    # ---------------------------------------------------------- итог
    def final_counts(self) -> Counter:
        out = Counter()
        for w, c in self.freq.items():
            out[w] = c
        for w, c in self.web.items():
            out[w] += c
        for w in self.ortho:
            out[w] = max(out[w], 2)
        # отсев: слово только из веб-списков с низким весом, русские буквы/мусор
        keep = Counter()
        for w, c in out.items():
            if not KY_OK.match(w) or len(w) > 40:
                continue
            if w not in self.ortho and RU_ONLY.search(w) and self.freq[w] < 3:
                continue
            if w in self.ortho or self.freq[w] >= 2 or (self.freq[w] >= 1 and self.web[w] >= 1) or self.web[w] >= 4:
                keep[w] = c
        return keep

    def context(self, vocab: Counter) -> Counter:
        """Пары соседних слов только для «путаемых» слов (уй/үй, кун/күн, он/өн ...)."""
        conf = set()
        for w, c in vocab.items():
            if c < 5 or len(w) > 25:
                continue
            for v in ky_text._confusion_variants(w, 1):
                if vocab.get(v, 0) >= 5:
                    conf.add(w)
                    conf.add(v)
        print(f"  путаемых слов: {len(conf)}")
        bi = Counter()
        for name, gen in self.texts:
            for line in gen():
                for sent in re.split(r"[.!?…;:\n]+", line):
                    ws = words_in(sent)
                    for a, b in zip(ws, ws[1:]):
                        if a in conf or b in conf:
                            bi[(a, b)] += 1
        return Counter({k: v for k, v in bi.items() if v >= 2})

    def write(self):
        vocab = self.final_counts()
        DATA.mkdir(exist_ok=True)
        with (DATA / "lexicon.tsv").open("w", encoding="utf8") as f:
            f.write("# основа\tчасть речи\tисточники. Собрано tools/build_data.py\n")
            for w in sorted(self.lex, key=str.lower):
                f.write(f"{w}\t{self.lex[w]}\t{','.join(sorted(self.src[w]))}\n")
        with gzip.open(DATA / "wordforms.tsv.gz", "wt", encoding="utf8") as f:
            f.write("# словоформа\tчастота. Собрано tools/build_data.py\n")
            for w, c in sorted(vocab.items(), key=lambda x: (-x[1], x[0])):
                f.write(f"{w}\t{c}\n")
        (DATA / "orthography.txt").write_text(
            "# слова, подтверждённые словарями (уровень A)\n"
            + "\n".join(sorted(w for w in self.ortho if KY_OK.match(w))) + "\n", encoding="utf8")
        bi = self.context(vocab)
        with gzip.open(DATA / "context.tsv.gz", "wt", encoding="utf8") as f:
            f.write("# слово1 слово2\tсколько раз рядом (только путаемые слова)\n")
            for (a, b), c in sorted(bi.items(), key=lambda x: -x[1]):
                f.write(f"{a} {b}\t{c}\n")
        print(f"основ: {len(self.lex)}, словоформ: {len(vocab)}, по словарям: {len(self.ortho)}, "
              f"пар контекста: {len(bi)}, слов в текстах: {sum(n for _, n in self.stats)}")


def main(src: str, holdout: set):
    s = Path(src)
    b = Builder()

    def txt_lines(p):
        return lambda: iter(p.read_text(encoding="utf8", errors="ignore").splitlines())

    def json_texts(p, pick):
        return lambda: iter(pick(json.loads(p.read_text(encoding="utf8"))))

    steps = [
        # уровень A
        ("apertium-kir/apertium-kir.kir.lexc", b.apertium),
        ("MasterAlish_kyrgyz_tili/dictionaries/karasaev.json", b.karasaev),
        ("MasterAlish_kyrgyz_tili/dictionaries/tushundurmo.sql", b.tushundurmo),
        ("MasterAlish_kyrgyz_tili/db.sqlite3", b.kyrgyz_tili_db),
        ("MasterAlish_kyrgyz_tili/dictionaries/karasaev_word_forms.xlsx", b.xlsx_forms),
        ("unimorph_kir/kir", b.unimorph),
        ("Loctor-agar_kyrgyzstan_names/names.csv", b.names),
        ("web/wikipron.tsv", b.wikipron),
        ("UniversalDependencies_UD_Kyrgyz-KTMU/ky_ktmu-ud-train.conllu", b.conllu),
        ("UniversalDependencies_UD_Kyrgyz-KTMU/ky_ktmu-ud-test.conllu", b.conllu),
        ("UniversalDependencies_UD_Kyrgyz-TueCL/ky_tuecl-ud-test.conllu", b.conllu),
        # уровень B
        ("text-analytics-kyrgyz-keyboard/word_freq.tsv", b.corpus_freq),
        # уровень C
        ("web/tess_lstm_wordlist.txt", b.wordlist),
        ("web/tess_wordlist.txt", b.wordlist),
        ("web/fineweb95.txt", b.wordlist),
        ("web/fineweb85.txt", b.wordlist),
        ("web/heliport_kir.word.model", b.wordlist),
        ("web/uasr_words.txt", b.wordlist),
        ("web/justext_stop.txt", b.wordlist),
    ]
    for rel, fn in steps:
        p = s / rel
        if not p.exists():
            print(f"  пропущено: {rel}")
            continue
        before = (len(b.lex), len(b.freq), len(b.web))
        fn(p)
        print(f"  {rel}: +{len(b.lex) - before[0]} основ, +{len(b.freq) - before[1]} словоформ, "
              f"+{len(b.web) - before[2]} из веб-списков")

    texts = [
        ("wikipedia", [s / "wiki/wiki-0.tfrecord", s / "wiki/wiki-1.tfrecord"], "tfrecord"),
        ("bible", [s / "Arclud_KyrgyzBible/app/src/main/assets/books.json"], "bible"),
        ("tafsir", [s / "saparaliev_quran-ky/tafsir/kyrgyz-mokhtasar.json"], "tafsir"),
        ("tesseract-text", [s / "web/tess_lstm_training.txt", s / "web/tess_training.txt"], "txt"),
        ("rhvoice", [s / "web/rhvoice_text1.txt"], "txt"),
        ("ted", [s / "web/ted_ky.txt"], "txt"),
        ("common-voice", [s / "cv/ky_sentences.txt"], "txt"),
        ("hplt", [s / "web/hplt_b1.tsv"], "txt"),
        ("folklore+official", sorted((s / "qylymcom_jany-latyn/apps/web/src/lib/sample-texts").glob("*.txt")), "txt"),
        ("ner-news", sorted((s / "Akyl-AI_KyrgyzNER/data").glob("*.txt")), "txt"),
    ]
    for name, paths, kind in texts:
        if name in holdout:
            print(f"  отложено для проверки: {name}")
            continue
        for p in paths:
            if not p.exists():
                print(f"  пропущено: {p}")
                continue
            if kind == "tfrecord":
                gen = (lambda p=p: Builder.tfrecord_lines(p))
            elif kind == "bible":
                gen = json_texts(p, lambda d: (v["text"] for v in d["verses"]))
            elif kind == "tafsir":
                gen = json_texts(p, lambda d: ((v.get("text", "") if isinstance(v, dict) else str(v)) for v in d.values()))
            else:
                gen = txt_lines(p)
            before = sum(b.freq.values())
            b.add_text(f"{name}:{p.name}", gen)
            print(f"  {name}/{p.name}: {sum(b.freq.values()) - before} слов текста")
    b.write()


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    hold = set()
    if "--holdout" in sys.argv:
        hold = set(sys.argv[sys.argv.index("--holdout") + 1].split(","))
        args = [a for a in args if a not in hold]
    main(args[0], hold)
