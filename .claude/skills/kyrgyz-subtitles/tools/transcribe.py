#!/usr/bin/env python3
"""Кыргызская речь -> слова с таймингами -> исправление -> SRT (стиль «Эталон»).

Движки распознавания (--engine):
  whisper  (по умолчанию) nineninesix/kyrgyz-whisper-medium — Whisper, дообученный на кыргызском,
           Apache-2.0 (можно для коммерции). Другие: the-cramer-project/AkylAI-STT-small (Apache-2.0)
           или ваша дообученная модель (finetune.py) через --model.
  gigaam   GigaAM-Multilingual MLX — быстро и офлайн на Mac с Apple Silicon (MIT),
           ставится: uv tool install gigaam-multilingual-mlx
  mms      facebook/mms-1b-all, адаптер kir (CC-BY-NC — только некоммерческие проекты)
Обычный Whisper от OpenAI кыргызский не поддерживает (ошибается в 67–95% слов).

Установка:  pip install torch transformers accelerate  + ffmpeg (brew install ffmpeg)

Примеры:
  python3 transcribe.py ролик.mp4                       # -> ролик.srt, ролик.asr.srt, ролик.words.json
  python3 transcribe.py ролик.mp4 --engine gigaam
  python3 transcribe.py ролик.mp4 --model путь/к/своей/модели
  python3 transcribe.py --from-words ролик.words.json   # пересобрать SRT после правки слов
После правки титров: python3 learn.py compare ролик.asr.srt ролик_final.srt — навык выучит ошибки.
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
DEFAULT_MODELS = {
    "whisper": "nineninesix/kyrgyz-whisper-medium",
    "mms": "facebook/mms-1b-all",
}


def _words_from_chunks(chunks) -> list:
    words = []
    for ch in chunks:
        t0, t1 = ch["timestamp"]
        text = ch["text"].strip()
        if not text or t0 is None:
            continue
        if t1 is None:
            t1 = t0 + 0.4
        words.append({"word": text, "start": round(float(t0), 3), "end": round(float(t1), 3)})
    return words


def run_hf(wav: Path, engine: str, model: str, device: str | None) -> list:
    import torch
    from transformers import pipeline

    dev = device or ("cuda" if torch.cuda.is_available() else
                     "mps" if getattr(torch.backends, "mps", None) and torch.backends.mps.is_available() else "cpu")
    kwargs = {}
    if engine == "mms":
        kwargs["model_kwargs"] = {"target_lang": "kir", "ignore_mismatched_sizes": True}
    asr = pipeline("automatic-speech-recognition", model=model, device=dev, **kwargs)
    if engine == "mms":
        asr.tokenizer.set_target_lang("kir")
        asr.model.load_adapter("kir")
        res = asr(str(wav), chunk_length_s=20, stride_length_s=(4, 2), return_timestamps="word")
    else:
        res = asr(str(wav), chunk_length_s=30, batch_size=4, return_timestamps="word",
                  generate_kwargs={"task": "transcribe"})
    return _words_from_chunks(res.get("chunks", []))


def _find_words(obj):
    """Ищет в JSON список слов вида {text|word, start, end}."""
    if isinstance(obj, list) and obj and isinstance(obj[0], dict) and "start" in obj[0] \
            and ("text" in obj[0] or "word" in obj[0]):
        return obj
    if isinstance(obj, dict):
        for k in ("words", "segments", "chunks"):
            if k in obj:
                r = _find_words(obj[k])
                if r:
                    return r
        for v in obj.values():
            r = _find_words(v)
            if r:
                return r
    if isinstance(obj, list):
        out = []
        for v in obj:
            r = _find_words(v)
            if r:
                out.extend(r)
        return out or None
    return None


def run_gigaam(wav: Path, variant: str | None) -> list:
    exe = shutil.which("gigaam-stt")
    if not exe:
        sys.exit("Не найден gigaam-stt. Установка (Mac M1+): brew install uv && uv tool install gigaam-multilingual-mlx")
    out = wav.with_suffix(".json")
    cmd = [exe, str(wav), "--format", "json", "--output", str(out)]
    if variant:
        cmd += ["--variant", variant]
    subprocess.run(cmd, check=True)
    items = _find_words(json.loads(out.read_text(encoding="utf8"))) or []
    return [{"word": str(w.get("text", w.get("word", ""))).strip(),
             "start": round(float(w["start"]), 3), "end": round(float(w["end"]), 3)}
            for w in items if str(w.get("text", w.get("word", ""))).strip()]


def run_asr(wav: Path, engine: str, model: str | None, device: str | None) -> list:
    if engine == "gigaam":
        return run_gigaam(wav, model)
    return run_hf(wav, engine, model or DEFAULT_MODELS[engine], device)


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
    p.add_argument("--engine", choices=["whisper", "gigaam", "mms"], default="whisper")
    p.add_argument("--model", help="модель Hugging Face или папка (для gigaam — вариант int8/int6/int4)")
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
        print(f"2/3 Распознаю речь ({a.engine} {a.model or DEFAULT_MODELS.get(a.engine, '')})…", file=sys.stderr)
        words = run_asr(wav, a.engine, a.model, a.device)
        # «сырой» результат модели — для обучения: learn.py compare ролик.asr.srt ролик_final.srt
        raw = group([dict(w) for w in words], a.chars, a.lines, a.max_dur, a.gap)
        base.with_suffix(".asr.srt").write_text(to_srt(raw), encoding="utf8")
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
