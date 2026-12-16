#!/usr/bin/env python3
"""Кыргызская речь -> слова с таймингами -> исправление -> SRT (стиль «Эталон»).

Модель по умолчанию — Meta MMS (facebook/mms-1b-all, адаптер "kir"): поддерживает
кыргызский и даёт тайминги по словам. Можно подставить любую дообученную
на кыргызском модель Whisper / wav2vec2 с Hugging Face через --model.
(Обычный Whisper от OpenAI кыргызский язык не поддерживает.)

Установка (один раз, на компьютере с монтажом):
  pip install torch transformers accelerate
  # и ffmpeg: macOS — brew install ffmpeg, Windows — winget install ffmpeg

Примеры:
  python3 transcribe.py ролик.mp4                     # -> ролик.srt + ролик.words.json
  python3 transcribe.py ролик.mp4 --chars 22 --lines 2
  python3 transcribe.py ролик.mp4 --model <hf-модель-whisper-kyrgyz>
  python3 transcribe.py --from-words ролик.words.json  # пересобрать SRT после правки слов
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ky_text  # noqa: E402

PUNCT_END = ".!?…"


# ---------------------------------------------------------------- аудио
def extract_audio(src: Path) -> Path:
    if not shutil.which("ffmpeg"):
        sys.exit("Нужен ffmpeg (macOS: brew install ffmpeg; Windows: winget install ffmpeg)")
    out = Path(tempfile.mkdtemp()) / "audio16k.wav"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-vn", "-ac", "1",
                    "-ar", "16000", str(out)], check=True)
    return out


# ---------------------------------------------------------------- ASR
def run_asr(wav: Path, model: str, device: str | None) -> list:
    import torch
    from transformers import pipeline

    dev = device or ("cuda" if torch.cuda.is_available() else
                     "mps" if getattr(torch.backends, "mps", None) and torch.backends.mps.is_available() else "cpu")
    kwargs = {}
    if "mms" in model.lower():
        kwargs["model_kwargs"] = {"target_lang": "kir", "ignore_mismatched_sizes": True}
    asr = pipeline("automatic-speech-recognition", model=model, device=dev, **kwargs)
    if "mms" in model.lower():
        # адаптер языка
        asr.tokenizer.set_target_lang("kir")
        asr.model.load_adapter("kir")
    res = asr(str(wav), chunk_length_s=20, stride_length_s=(4, 2), return_timestamps="word")
    words = []
    for ch in res.get("chunks", []):
        t0, t1 = ch["timestamp"]
        text = ch["text"].strip()
        if not text:
            continue
        if t1 is None:
            t1 = t0 + 0.4
        words.append({"word": text, "start": round(float(t0), 3), "end": round(float(t1), 3)})
    return words


# ---------------------------------------------------------------- исправление
def correct_words(words: list, custom: dict) -> tuple[list, list]:
    """Исправляет каждое слово отдельно, тайминги не меняются."""
    changes, todo = [], []
    for w in words:
        fixed, ch = ky_text.fix_text(w["word"], auto=True, custom=custom)
        if ch:
            changes.extend(ch)
            w["raw"] = w["word"]
            w["word"] = fixed
        for word, st, sugg in ky_text.check_text(fixed):
            w["check"] = {"status": st, "suggestions": sugg}
            todo.append((word, st, sugg, w["start"]))
    return words, changes, todo


# ---------------------------------------------------------------- SRT
def _wrap(text: str, chars: int, lines: int) -> str:
    """Перенос на строки (≈chars символов), строки примерно равной длины."""
    if len(text) <= chars or lines < 2:
        return text
    words = text.split()
    best, best_cost = text, 1e9
    for i in range(1, len(words)):
        a, b = " ".join(words[:i]), " ".join(words[i:])
        cost = abs(len(a) - len(b)) + 100 * (max(len(a), len(b)) > chars)
        if cost < best_cost:
            best, best_cost = a + "\n" + b, cost
    return best


def group(words: list, chars: int, lines: int, max_dur: float, gap: float) -> list:
    """Слова -> субтитры: рвём по паузе, по точке и по длине."""
    limit = chars * lines
    subs, cur = [], []
    for w in words:
        if cur:
            text = " ".join(x["word"] for x in cur + [w])
            pause = w["start"] - cur[-1]["end"]
            if (len(text) > limit or pause > gap or w["end"] - cur[0]["start"] > max_dur
                    or cur[-1]["word"][-1:] in PUNCT_END):
                subs.append(cur)
                cur = []
        cur.append(w)
    if cur:
        subs.append(cur)
    out = []
    for i, ws in enumerate(subs):
        start, end = ws[0]["start"], ws[-1]["end"]
        end = max(end, start + 0.7)  # минимум 0.7 с на экране
        if i + 1 < len(subs):
            end = min(end + 0.15, subs[i + 1][0]["start"])
        out.append({"start": start, "end": end,
                    "text": _wrap(" ".join(x["word"] for x in ws), chars, lines),
                    "words": ws})
    return out


def _ts(t: float) -> str:
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02}:{m:02}:{s:02},{ms:03}"


def to_srt(subs: list) -> str:
    return "\n".join(f"{i}\n{_ts(s['start'])} --> {_ts(s['end'])}\n{s['text']}\n"
                     for i, s in enumerate(subs, 1))


# ---------------------------------------------------------------- CLI
def main() -> None:
    p = argparse.ArgumentParser(description="Кыргызская речь -> SRT")
    p.add_argument("media", nargs="?", help="видео/аудио")
    p.add_argument("--from-words", help="готовый .words.json (без распознавания)")
    p.add_argument("--model", default="facebook/mms-1b-all")
    p.add_argument("--device", help="cpu / cuda / mps")
    p.add_argument("--chars", type=int, default=22, help="символов в строке (Эталон: 22)")
    p.add_argument("--lines", type=int, default=2)
    p.add_argument("--max-dur", type=float, default=3.5)
    p.add_argument("--gap", type=float, default=0.6, help="пауза, после которой новый титр")
    p.add_argument("--custom", help="TSV: неправильно<TAB>правильно (имена, бренды)")
    p.add_argument("-o", "--out", help="путь .srt")
    a = p.parse_args()

    if a.from_words:
        src = Path(a.from_words)
        words = json.loads(src.read_text(encoding="utf8"))
        base = src.with_name(src.name.replace(".words.json", ""))
    elif a.media:
        src = Path(a.media)
        base = src.with_suffix("")
        print("1/3 Извлекаю звук…", file=sys.stderr)
        wav = extract_audio(src)
        print(f"2/3 Распознаю речь ({a.model})…", file=sys.stderr)
        words = run_asr(wav, a.model, a.device)
    else:
        p.error("укажите видео или --from-words")

    print("3/3 Проверяю кыргызскую орфографию…", file=sys.stderr)
    words, changes, todo = correct_words(words, ky_text.load_custom(a.custom))
    for old, new, why in changes:
        print(f"  исправлено: {old} -> {new} ({why})", file=sys.stderr)
    subs = group(words, a.chars, a.lines, a.max_dur, a.gap)

    out = Path(a.out) if a.out else base.with_suffix(".srt")
    out.write_text(to_srt(subs), encoding="utf8")
    base.with_suffix(".words.json").write_text(json.dumps(words, ensure_ascii=False, indent=1), encoding="utf8")
    print(f"SRT: {out}  ({len(subs)} титров, {len(words)} слов)", file=sys.stderr)
    if todo:
        print("Проверьте по смыслу (! — подозрительно, ? — неизвестно):", file=sys.stderr)
        for word, st, sugg, t in todo:
            print(f"  {_ts(t)}  {'?' if st == 'unknown' else '!'} {word} -> {', '.join(sugg) or '—'}",
                  file=sys.stderr)


if __name__ == "__main__":
    main()
