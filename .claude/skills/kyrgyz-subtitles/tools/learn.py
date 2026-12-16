#!/usr/bin/env python3
"""Обучение навыка на ваших исправлениях.

Всё выученное хранится в data/learned/ (обычные текстовые файлы, их видно в git):
  words.tsv   слово <TAB> сколько раз подтверждено
  fixes.tsv   неправильно <TAB> правильно <TAB> сколько раз так исправляли
  stems.tsv   основа <TAB> часть речи (новые слова, имена, бренды)
  history.log что и когда выучено

Команды:
  python3 learn.py compare ролик.asr.srt ролик_final.srt  # сравнить «до» и «после», выучить разницу
  python3 learn.py text одобренный_текст.txt ...           # выучить все слова из проверенного текста
  python3 learn.py word Нурбек NP                          # новое слово/имя (суффиксы распознаются сами)
  python3 learn.py fix квартираныз квартираңыз             # конкретное исправление
  python3 learn.py forget уй                               # забыть слово/исправление
  python3 learn.py stats                                   # что уже выучено
  python3 learn.py dataset ролик.mp4 ролик_final.srt папка # нарезать аудио+текст для дообучения модели
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import difflib
import re
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ky_text  # noqa: E402

L = ky_text.LEARNED
WORDS, FIXES, STEMS, LOG = L / "words.tsv", L / "fixes.tsv", L / "stems.tsv", L / "history.log"
HEAD = {
    WORDS: "# слово\tсколько раз подтверждено (learn.py)\n",
    FIXES: "# неправильно\tправильно\tсколько раз (learn.py)\n",
    STEMS: "# основа\tчасть речи: N V A ADV NP ABBR X (learn.py)\n",
}


# ---------------------------------------------------------------- хранилище
def _read(path: Path) -> list:
    return list(ky_text._tsv(path))


def _write(path: Path, rows: list) -> None:
    L.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf8") as f:
        f.write(HEAD.get(path, ""))
        for r in rows:
            f.write("\t".join(map(str, r)) + "\n")


def _log(msg: str) -> None:
    L.mkdir(parents=True, exist_ok=True)
    with LOG.open("a", encoding="utf8") as f:
        f.write(f"{dt.datetime.now():%Y-%m-%d %H:%M}\t{msg}\n")


def add_words(words) -> int:
    cnt = Counter({r[0]: int(r[1]) for r in _read(WORDS) if len(r) > 1 and r[1].isdigit()})
    new = 0
    for w in words:
        w = w.lower()
        if w not in cnt:
            new += 1
        cnt[w] += 1
    _write(WORDS, sorted(cnt.items(), key=lambda x: (-x[1], x[0])))
    return new


def add_fix(wrong: str, right: str) -> int:
    wrong, right = wrong.lower().strip(), right.strip()
    rows = {r[0]: [r[1], int(r[2]) if len(r) > 2 and r[2].isdigit() else 1] for r in _read(FIXES) if len(r) > 1}
    if wrong == right.lower():
        return 0
    if wrong in rows and rows[wrong][0].lower() == right.lower():
        rows[wrong][1] += 1
    else:
        rows[wrong] = [right, 1]
    _write(FIXES, sorted(([k] + v for k, v in rows.items()), key=lambda r: r[0]))
    return rows[wrong][1]


def add_stem(stem: str, pos: str) -> None:
    rows = {r[0]: (r[1] if len(r) > 1 else "X") for r in _read(STEMS)}
    rows[stem] = pos
    _write(STEMS, sorted(rows.items()))


# ---------------------------------------------------------------- чтение текстов
def read_text(path: str) -> str:
    """Текст из .srt (без номеров и таймкодов) или .txt."""
    s = Path(path).read_text(encoding="utf-8-sig")
    if path.lower().endswith((".srt", ".vtt")):
        s = "\n".join(l for l in s.splitlines()
                      if l.strip() and "-->" not in l and not l.strip().isdigit() and l.strip() != "WEBVTT")
    return ky_text.normalize_chars(s)


def tokens(text: str) -> list:
    return [m.group(0) for m in ky_text.TOKEN_RE.finditer(text)]


# ---------------------------------------------------------------- команды
def cmd_compare(orig: str, final: str) -> None:
    a, b = tokens(read_text(orig)), tokens(read_text(final))
    sm = difflib.SequenceMatcher(a=[x.lower() for x in a], b=[x.lower() for x in b], autojunk=False)
    learned = []
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op != "replace":
            continue
        src, dst = a[i1:i2], b[j1:j2]
        if len(src) == len(dst):
            for x, y in zip(src, dst):
                if x.lower() != y.lower():
                    learned.append((x, y, add_fix(x, y)))
        elif len(src) <= 3 and len(dst) <= 3:  # склейка/разрыв: «ремонт тоо» -> «ремонттоо»
            x, y = " ".join(src), " ".join(dst)
            learned.append((x, y, add_fix(x, y)))
    new = add_words(w for w in b)
    for x, y, n in learned:
        print(f"  выучено: {x} -> {y}" + (f"  (уже {n} раз)" if n > 1 else ""))
        _log(f"fix\t{x}\t{y}")
    print(f"Исправлений: {len(learned)}, новых слов: {new}, всего слов подтверждено: {len(b)}")
    _log(f"compare\t{orig}\t{final}\t{len(learned)} fixes, {new} new words")


def cmd_text(files: list) -> None:
    total = new = 0
    for f in files:
        ws = tokens(read_text(f))
        total += len(ws)
        new += add_words(ws)
        _log(f"text\t{f}\t{len(ws)} words")
    print(f"Выучено из текстов: {total} слов, из них новых: {new}")


def cmd_stats() -> None:
    w, f, s = _read(WORDS), _read(FIXES), _read(STEMS)
    print(f"Подтверждённых слов: {len(w)}\nИсправлений: {len(f)}\nНовых основ: {len(s)}")
    for r in sorted(f, key=lambda r: -int(r[2]) if len(r) > 2 and r[2].isdigit() else 0)[:15]:
        print(f"  {r[0]} -> {r[1]}  ×{r[2] if len(r) > 2 else 1}")
    if LOG.exists():
        print("Последнее:\n" + "\n".join("  " + l for l in LOG.read_text(encoding="utf8").splitlines()[-5:]))


def cmd_forget(word: str) -> None:
    w = word.lower()
    for path in (WORDS, FIXES, STEMS):
        rows = _read(path)
        keep = [r for r in rows if r[0].lower() != w and not (path == FIXES and len(r) > 1 and r[1].lower() == w)]
        if len(keep) != len(rows):
            _write(path, keep)
            print(f"  убрано из {path.name}: {len(rows) - len(keep)}")
    _log(f"forget\t{word}")


def _srt_items(path: str) -> list:
    s = Path(path).read_text(encoding="utf-8-sig").replace("\r\n", "\n")
    out = []
    for block in re.split(r"\n\s*\n", s.strip()):
        lines = block.splitlines()
        for i, l in enumerate(lines):
            if "-->" in l:
                t0, t1 = [x.strip().replace(",", ".") for x in l.split("-->")]
                sec = lambda t: sum(float(p) * m for p, m in zip(t.split(":")[::-1], (1, 60, 3600)))  # noqa: E731
                out.append((sec(t0), sec(t1), " ".join(lines[i + 1:]).strip()))
                break
    return out


def cmd_dataset(media: str, srt: str, out: str) -> None:
    """Аудиофрагменты + исправленный текст в формате Hugging Face «audiofolder».
    Копите такие наборы с каждого ролика — на них дообучается модель (finetune.py)."""
    if not shutil.which("ffmpeg"):
        sys.exit("Нужен ffmpeg")
    o = Path(out)
    (o / "audio").mkdir(parents=True, exist_ok=True)
    meta = o / "metadata.csv"
    new_file = not meta.exists()
    stem = Path(media).stem
    n = 0
    with meta.open("a", encoding="utf8", newline="") as f:
        w = csv.writer(f)
        if new_file:
            w.writerow(["file_name", "transcription"])
        for i, (t0, t1, text) in enumerate(_srt_items(srt), 1):
            if t1 - t0 < 0.4 or not text:
                continue
            name = f"audio/{stem}_{i:04d}.wav"
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{max(0, t0 - 0.1):.3f}",
                            "-to", f"{t1 + 0.15:.3f}", "-i", media, "-vn", "-ac", "1", "-ar", "16000",
                            str(o / name)], check=True)
            w.writerow([name, ky_text.normalize_chars(text)])
            n += 1
    _log(f"dataset\t{media}\t{n} clips")
    print(f"Добавлено фрагментов: {n} -> {meta}")


def main() -> None:
    p = argparse.ArgumentParser(description="Обучение кыргызского навыка")
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("compare"); c.add_argument("original"); c.add_argument("final")
    t = sub.add_parser("text"); t.add_argument("files", nargs="+")
    w = sub.add_parser("word"); w.add_argument("word"); w.add_argument("pos", nargs="?", default="X")
    f = sub.add_parser("fix"); f.add_argument("wrong"); f.add_argument("right")
    g = sub.add_parser("forget"); g.add_argument("word")
    sub.add_parser("stats")
    d = sub.add_parser("dataset"); d.add_argument("media"); d.add_argument("srt"); d.add_argument("out")
    a = p.parse_args()

    if a.cmd == "compare":
        cmd_compare(a.original, a.final)
    elif a.cmd == "text":
        cmd_text(a.files)
    elif a.cmd == "word":
        add_stem(ky_text.normalize_chars(a.word), a.pos.upper())
        add_words([ky_text.normalize_chars(a.word)])
        _log(f"word\t{a.word}\t{a.pos}")
        print(f"Выучено слово: {a.word} [{a.pos.upper()}] — его формы с суффиксами тоже будут распознаваться")
    elif a.cmd == "fix":
        n = add_fix(ky_text.normalize_chars(a.wrong), ky_text.normalize_chars(a.right))
        _log(f"fix\t{a.wrong}\t{a.right}")
        print(f"Выучено: {a.wrong} -> {a.right} (×{n})")
    elif a.cmd == "forget":
        cmd_forget(a.word)
    elif a.cmd == "stats":
        cmd_stats()
    elif a.cmd == "dataset":
        cmd_dataset(a.media, a.srt, a.out)


if __name__ == "__main__":
    main()
