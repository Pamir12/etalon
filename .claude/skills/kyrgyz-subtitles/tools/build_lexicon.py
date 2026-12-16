#!/usr/bin/env python3
"""Собирает data/lexicon.tsv (слово<TAB>часть_речи) из словаря Apertium-kir.

Источник: https://github.com/apertium/apertium-kir (GPL-3.0), файл apertium-kir.kir.lexc.
Запуск:  python3 build_lexicon.py путь/к/apertium-kir.kir.lexc
"""
import re
import sys
from pathlib import Path

SECTIONS = {
    "Nouns": "N", "Verbs": "V", "Adjectives": "A", "Adverbs": "ADV",
    "ProperNouns": "NP", "Abbreviations": "ABBR", "Conjunctions": "CNJ",
    "Determiners": "DET", "Numerals": "NUM", "Pronouns": "PRN",
    "Postpositions": "POST", "Interjections": "IJ", "Postadverbs": "PART",
    "Copula": "COP",
}
ENTRY = re.compile(r"^\s*([^!;\s][^;!]*?)\s+[A-Za-z0-9\-_]+\s*;")
CYR = re.compile(r"^[а-яёңөүА-ЯЁҢӨҮ\-]+$")


def clean(side: str) -> str:
    side = re.sub(r"%<[^>]*%>", "", side)      # теги <n>, <v> ...
    side = re.sub(r"%\{[^}]*%\}", "", side)    # архифонемы {A}, {I} ...
    side = side.replace("%", "")
    return side.strip()


def main(src: str) -> None:
    section = None
    out = {}
    for line in Path(src).read_text(encoding="utf8").splitlines():
        m = re.match(r"^LEXICON\s+(\S+)", line)
        if m:
            section = SECTIONS.get(m.group(1))
            continue
        if not section:
            continue
        m = ENTRY.match(line)
        if not m:
            continue
        pair = m.group(1)
        upper, _, lower = pair.partition(":")
        # лемма — верхняя сторона до первого тега, поверхность — нижняя
        for form in {clean(upper.split("%<")[0]), clean(lower or upper)}:
            if len(form) < 1 or not CYR.match(form):
                continue
            key = form if section in ("NP", "ABBR") else form.lower()
            out.setdefault(key, section)
    dst = Path(__file__).resolve().parent.parent / "data" / "lexicon.tsv"
    with dst.open("w", encoding="utf8") as f:
        f.write("# Источник: Apertium-kir (GPL-3.0) + data/extra_words.tsv\n")
        for w in sorted(out):
            f.write(f"{w}\t{out[w]}\n")
    print(f"{len(out)} слов -> {dst}")


if __name__ == "__main__":
    main(sys.argv[1])
