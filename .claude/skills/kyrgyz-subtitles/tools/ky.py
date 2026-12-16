#!/usr/bin/env python3
"""ky — одна команда для всего навыка.

  ky ролик.mp4                     видео -> ролик.srt (исправленный) + отчёт что проверить
  ky ролик.mp4 --engine gigaam     то же на Mac M1+ (быстро, офлайн)
  ky check "текст" | файл.srt      найти ошибки (? неизвестно, ! подозрительно)
  ky fix файл.srt                  исправить уверенные ошибки -> файл_ky.srt
  ky word слово                    разобрать слово: основа + суффиксы, есть ли в словаре
  ky learn ролик.asr.srt ролик_final.srt   выучить ваши правки после монтажа
  ky teach уй үй | ky teach Нурбек NP      выучить одно исправление или новое слово
  ky stats                         что уже выучено
  ky letters                       алфавит

После install.sh команда `ky` доступна в Терминале из любой папки.
"""
import subprocess
import sys
from pathlib import Path

TOOLS = Path(__file__).resolve().parent
MEDIA = (".mp4", ".mov", ".m4v", ".mkv", ".avi", ".mxf", ".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg", ".webm")


def run(script: str, *args) -> int:
    return subprocess.call([sys.executable, str(TOOLS / script), *args])


def main() -> int:
    a = sys.argv[1:]
    if not a or a[0] in ("-h", "--help", "help"):
        print(__doc__)
        return 0
    cmd = a[0]
    if Path(cmd).suffix.lower() in MEDIA:
        return run("transcribe.py", *a)
    if cmd == "check":
        rest = a[1:]
        if len(rest) == 1 and Path(rest[0]).exists():
            return run("ky_text.py", "check", "--file", rest[0])
        return run("ky_text.py", "check", " ".join(rest))
    if cmd == "fix":
        return run("ky_text.py", "fix", *a[1:])
    if cmd in ("word", "analyze"):
        sys.path.insert(0, str(TOOLS))
        import ky_text as k
        for w in a[1:]:
            w = k.normalize_chars(w)
            lv = k.trust_level(w)
            r = k.analyze_strict(w) or k.analyze(w)
            st, sugg, _ = k.word_status(w)
            src = {2: "есть в словаре", 1: "собрано из словарной основы", 0: "в словарях нет"}[lv]
            parts = f"{r[0]}" + "".join(" + " + x for x in r[1]) if r else "не разбирается"
            print(f"{w}: {src}; разбор: {parts}; частота {k.wordforms().get(w.lower(), 0)}")
            if st != "ok":
                print(f"   {'?' if st == 'unknown' else '!'} возможно: {', '.join(sugg)}")
        return 0
    if cmd == "learn":
        if len(a) == 3:
            return run("learn.py", "compare", a[1], a[2])
        return run("learn.py", "text", *a[1:])
    if cmd == "teach":
        if len(a) == 3 and a[2].upper() in ("N", "V", "A", "ADV", "NP", "ABBR", "X"):
            return run("learn.py", "word", a[1], a[2])
        if len(a) == 3:
            return run("learn.py", "fix", a[1], a[2])
        return run("learn.py", "word", a[1])
    if cmd in ("stats", "forget", "dataset"):
        return run("learn.py", *a)
    if cmd == "letters":
        return run("ky_text.py", "letters")
    print(f"Не понял команду: {cmd}\n{__doc__}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
