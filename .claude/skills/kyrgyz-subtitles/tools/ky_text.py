#!/usr/bin/env python3
"""Кыргызский текст: нормализация букв, проверка слов, морфоразбор, исправление субтитров.

Без внешних зависимостей (только Python 3.8+). Работает с .txt и .srt.

Примеры:
  python3 ky_text.py letters                      # алфавит из 36 букв
  python3 ky_text.py check "Биз уйдо отурабыз"     # найти неизвестные слова
  python3 ky_text.py analyze үйлөрүбүздөн          # разобрать слово на основу и суффиксы
  python3 ky_text.py fix subs.srt -o subs_ky.srt  # исправить буквы и частые ошибки
  python3 ky_text.py fix subs.srt --report        # только отчёт, без записи
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

# ---------------------------------------------------------------- алфавит
ALPHABET = "АБВГДЕЁЖЗИЙКЛМНҢОӨПРСТУҮФХЦЧШЩЪЫЬЭЮЯ"  # 36 букв
LOWER = ALPHABET.lower()
KY_ONLY = "ңөү"  # буквы, которых нет в русском
VOWELS = set("аеёиоөуүыэюя")

# Похожие символы, которые путают ASR, OCR и раскладки -> правильная кыргызская буква
CHAR_FIX = {
    # латиница, похожая на кириллицу
    "a": "а", "c": "с", "e": "е", "o": "о", "p": "р", "x": "х", "y": "у", "k": "к",
    "A": "А", "B": "В", "C": "С", "E": "Е", "H": "Н", "K": "К", "M": "М", "O": "О",
    "P": "Р", "T": "Т", "X": "Х", "Y": "У",
    # старые раскладки и соседние алфавиты
    "ӊ": "ң", "Ӊ": "Ң", "ӈ": "ң", "Ӈ": "Ң", "ҥ": "ң", "Ҥ": "Ң", "ŋ": "ң", "Ŋ": "Ң",
    "ѳ": "ө", "Ѳ": "Ө", "ɵ": "ө", "Ɵ": "Ө", "ö": "ө", "Ö": "Ө",
    "ү": "ү", "ұ": "у", "Ұ": "У", "ü": "ү", "Ü": "Ү", "γ": "ү", "ʏ": "ү",
    "ғ": "г", "Ғ": "Г", "қ": "к", "Қ": "К", "һ": "х", "Һ": "Х",
    "і": "и", "І": "И", "ә": "э", "Ә": "Э", "ї": "и", "є": "е",
    # типографика
    "\u00ad": "", "\u200b": "", "\u200c": "", "\u200d": "", "\ufeff": "",
}
WORD_RE = re.compile(r"[A-Za-zА-Яа-яЁёҢңӨөҮүӊӉӈӇҥҤŋŊѳѲɵƟöÖüÜγұҰғҒқҚһҺіІәӘ\-]+")


def normalize_chars(text: str) -> str:
    """Меняет похожие символы на кыргызские, только внутри кириллических слов."""
    def fix_word(m: re.Match) -> str:
        w = m.group(0)
        has_cyr = any("\u0400" <= ch <= "\u04ff" for ch in w)
        if not has_cyr:
            return w  # чисто латинское слово (бренд, ник) не трогаем
        return "".join(CHAR_FIX.get(ch, ch) for ch in w)
    return WORD_RE.sub(fix_word, text)


# ---------------------------------------------------------------- словари
LEARNED = DATA / "learned"


def _tsv(path: Path):
    if not path.exists():
        return
    for line in path.read_text(encoding="utf8").splitlines():
        if line.strip() and not line.startswith("#"):
            yield [x.strip() for x in line.split("\t")]


@lru_cache(maxsize=None)
def wordforms() -> dict:
    out = {}
    for parts in _tsv(DATA / "wordforms.tsv"):
        out[parts[0]] = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 1
    for p in sorted(DATA.glob("extra_words*.tsv")):
        for parts in _tsv(p):
            w = parts[0].lower()
            out[w] = max(out.get(w, 0), 50)
    # выученное: каждое подтверждённое слово весит как 20 употреблений в корпусе
    for parts in _tsv(LEARNED / "words.tsv"):
        n = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 1
        out[parts[0]] = max(out.get(parts[0], 0), 30) + 20 * n
    for parts in _tsv(LEARNED / "fixes.tsv"):  # правильный вариант исправления — тоже известное слово
        for w in parts[1].lower().split():
            out[w] = max(out.get(w, 0), 30)
    return out


@lru_cache(maxsize=None)
def lexicon() -> dict:
    out = {}
    for parts in _tsv(DATA / "lexicon.tsv"):
        out[parts[0].lower()] = parts[1] if len(parts) > 1 else "X"
    for p in sorted(DATA.glob("extra_words*.tsv")) + [LEARNED / "stems.tsv"]:
        for parts in _tsv(p):
            out[parts[0].lower()] = parts[1] if len(parts) > 1 else "X"
    return out


@lru_cache(maxsize=None)
def learned_fixes() -> dict:
    """{неправильно: (правильно, сколько раз пользователь так исправил)}"""
    out = {}
    for parts in _tsv(LEARNED / "fixes.tsv"):
        if len(parts) >= 2:
            out[parts[0].lower()] = (parts[1], int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else 1)
    return out


def reload() -> None:
    """Перечитать словари после обучения."""
    for f in (wordforms, lexicon, learned_fixes, analyze):
        f.cache_clear()


def is_stem(s: str) -> bool:
    return s in lexicon() or wordforms().get(s, 0) >= 3


# ---------------------------------------------------------------- морфология
# Гармония гласных: последний гласный основы -> (A, I, U)
HARMONY = {
    "а": "аыу", "я": "аыу", "ы": "аыу",
    "о": "оуу", "ё": "оуу",
    "у": "ауу", "ю": "ауу",
    "е": "еиү", "э": "еиү", "и": "еиү",
    "ө": "өүү",
    "ү": "өүү",
}
CONS = {"L": "лдт", "D": "дт", "N": "ндт", "G": "гк", "B": "бп"}

# Шаблоны суффиксов: A — низкий гласный (а/е/о/ө), I — высокий (ы/и/у/ү),
# U — у/ү, L/D/N/G/B — согласный с ассимиляцией.
SUFFIXES = """
LAр NIн GA NI DA DAн нА нДА нДАн нI нIн
Iм м Iң ң IңIз ңIз I сI IбIз бIз IңAр ңAр IңIздAр ңIздAр
LIк чIл чI сIз LUU DAгI GI DAй чA Iнчы нчы LAш DAш
мIн сIң бIз сIңAр сIздAр бI чI
BA BAй BAс DI A й Aт йт р Aр GAн чU AAр GIс мAк мAй
Iп п GAнчA GIчA GAлI GIлA сIн йIн AйIн AлI AйIк сA
Iл л Iн н Iш ш DIр GIз т UU оо өө Iк к Iшт шт
жAт бAт Aбыз бIз кIн ктIр
""".split()


def _realize(template: str, harm: str) -> set:
    """Все поверхностные формы шаблона при данной гармонии."""
    a, i, u = HARMONY[harm]
    forms = [""]
    for ch in template:
        if ch == "A":
            opts = a
        elif ch == "I":
            opts = i
        elif ch == "U":
            opts = u
        elif ch == "r":
            opts = "р"
        elif ch in CONS:
            opts = CONS[ch]
        else:
            opts = ch.lower()
        forms = [f + o for f in forms for o in opts]
    return set(forms)


@lru_cache(maxsize=None)
def suffix_table() -> dict:
    """{гармония: {поверхностный суффикс: шаблон}}"""
    table = {}
    for harm in HARMONY:
        t = {}
        for tmpl in SUFFIXES:
            for f in _realize(tmpl, harm):
                t.setdefault(f, tmpl)
        table[harm] = t
    return table


def last_vowel(s: str):
    for ch in reversed(s):
        if ch in VOWELS:
            return ch
    return None


def _stem_variants(stem: str, next_is_vowel: bool):
    yield stem
    if next_is_vowel and stem:
        # озвончение: китеп -> китеби, тарак -> тарагы
        if stem[-1] == "б":
            yield stem[:-1] + "п"
        if stem[-1] == "г":
            yield stem[:-1] + "к"
        # выпадение высокого гласного: мурду <- мурун, эрди <- эрин, орду <- орун
        if len(stem) >= 3 and stem[-1] not in VOWELS and stem[-2] not in VOWELS:
            for v in "ыиуү":
                yield stem[:-1] + v + stem[-1]


def _parse_suffixes(rest: str, prev: str, depth: int):
    """Разбирает хвост слова в цепочку суффиксов, соблюдая гармонию."""
    if not rest:
        return []
    if depth > 7:
        return None
    lv = last_vowel(prev)
    harms = [lv] if lv else list(HARMONY)  # без гласных (аббревиатура) — любая
    for harm in harms:
        table = suffix_table()[harm]
        for k in range(min(6, len(rest)), 0, -1):
            piece = rest[:k]
            if piece in table:
                tail = _parse_suffixes(rest[k:], prev + piece, depth + 1)
                if tail is not None:
                    return [piece] + tail
    return None


@lru_cache(maxsize=200_000)
def analyze(word: str):
    """Возвращает (основа, [суффиксы]) или None."""
    w = word.lower()
    if is_stem(w):
        return (w, [])
    # основа должна покрывать заметную часть слова (иначе "кв+ар+тыр+а..." проходит)
    for i in range(len(w) - 1, max(1, len(w) * 2 // 5 - 1), -1):
        surface, rest = w[:i], w[i:]
        for stem in _stem_variants(surface, rest[0] in VOWELS):
            if not is_stem(stem):
                continue
            chain = _parse_suffixes(rest, surface, 0)
            if chain is not None:
                return (stem, chain)
    return None


def is_known(word: str) -> bool:
    w = word.lower().strip("-")
    if not w:
        return True
    if "-" in w:
        return all(is_known(p) for p in w.split("-") if p)
    return w in wordforms() or analyze(w) is not None


# ---------------------------------------------------------------- подсказки
CONFUSIONS = [("о", "ө"), ("у", "ү"), ("н", "ң"), ("ы", "и"), ("е", "э"),
              ("к", "г"), ("п", "б"), ("т", "д"), ("ж", "ч"), ("с", "з"),
              ("ш", "ч"), ("а", "о"), ("е", "ө")]
CONF_MAP = {}
for x, y in CONFUSIONS:
    CONF_MAP.setdefault(x, set()).add(y)
    CONF_MAP.setdefault(y, set()).add(x)


def _score(w: str) -> int:
    return wordforms().get(w, 0) + (5 if analyze(w) else 0)


def _confusion_variants(w: str, max_changes: int = 2):
    seen = {w}
    frontier = {w}
    for _ in range(max_changes):
        nxt = set()
        for cur in frontier:
            for i, ch in enumerate(cur):
                for alt in CONF_MAP.get(ch, ()):
                    cand = cur[:i] + alt + cur[i + 1:]
                    if cand not in seen:
                        seen.add(cand)
                        nxt.add(cand)
        frontier = nxt
    # системная ошибка: все о->ө и у->ү сразу (журогум -> жүрөгүм)
    for a, b in (("о", "ө"), ("у", "ү"), ("ө", "о"), ("ү", "у")):
        seen.add(w.replace(a, b))
    both = w.replace("о", "ө").replace("у", "ү")
    seen.add(both)
    seen.add(both.replace("н", "ң"))
    seen.discard(w)
    return seen


def _edits1(w: str):
    letters = LOWER
    splits = [(w[:i], w[i:]) for i in range(len(w) + 1)]
    for a, b in splits:
        if b:
            yield a + b[1:]
        if len(b) > 1:
            yield a + b[1] + b[0] + b[2:]
        for c in letters:
            if b:
                yield a + c + b[1:]
            yield a + c + b


def suggest(word: str, limit: int = 5) -> list:
    w = word.lower()
    found = {}
    # 1) типичные путаницы ASR/раскладки: о/ө, у/ү, н/ң ...
    for cand in _confusion_variants(w, 2 if len(w) <= 12 else 1):
        if cand in wordforms() or analyze(cand):
            found[cand] = _score(cand) + 1000
    # 2) одна правка (только частотные слова, чтобы было быстро)
    if len(found) < limit:
        wf = wordforms()
        for cand in set(_edits1(w)):
            if cand in wf and cand not in found:
                found[cand] = wf[cand]
    # 3) слитно написанные слова: "менденуйго" -> "мен дагы"
    if not found:
        wf = wordforms()
        for i in range(2, len(w) - 1):
            a, b = w[:i], w[i:]
            if wf.get(a, 0) >= 20 and (wf.get(b, 0) >= 20 or analyze(b)):
                found[a + " " + b] = min(wf.get(a, 0), wf.get(b, 1))
    ranked = sorted(found, key=lambda k: -found[k])[:limit]
    return [_match_case(word, r) for r in ranked]


def _match_case(src: str, dst: str) -> str:
    if src.isupper() and len(src) > 1:
        return dst.upper()
    if src[:1].isupper():
        return dst[:1].upper() + dst[1:]
    return dst


# ---------------------------------------------------------------- текст / SRT
TOKEN_RE = re.compile(r"[А-Яа-яЁёҢңӨөҮү]+(?:-[А-Яа-яЁёҢңӨөҮү]+)*")


def _cand_score(c: str) -> int:
    wf = wordforms()
    r = analyze(c)
    by_stem = wf.get(r[0], 3) if r else 0      # частота основы (жүрөгү 302 > журок 21)
    return max(10 * wf.get(c, 0), by_stem)


def word_status(word: str):
    """("ok" | "suspect" | "unknown", [варианты], уверенность_автоисправления).

    suspect — слово существует, но вариант с ө/ү/ң... встречается намного чаще
    (уйдо -> үйдө, журок -> жүрөк). Такие слова решаются по контексту."""
    lw = word.lower()
    wf = wordforms()
    own = wf.get(lw, 0)
    lf = learned_fixes().get(lw)
    if lf:
        right, n = lf
        known = is_known(word)
        # неизвестное слово — исправляем сразу; существующее (уй/үй) — после 2 одинаковых правок
        return ("suspect" if known else "unknown"), [_match_case(word, right)], (not known or n >= 2)
    if not is_known(word):
        sugg = suggest(word)
        conf = [c for c in _confusion_variants(lw, 2) if c in wf or analyze(c)]
        dist = lambda c: sum(x != y for x, y in zip(c, lw))  # noqa: E731
        # частотная словоформа > слово с частотной основой > меньше замен
        conf.sort(key=lambda c: (-_cand_score(c), dist(c)))
        sure = False
        if len(conf) == 1:
            sure = True
        elif conf:
            sa, sb = _cand_score(conf[0]), _cand_score(conf[1])
            sure = sa >= 3 * max(1, sb) or (sa == sb and dist(conf[0]) < dist(conf[1]))
        if conf:
            sugg = [_match_case(word, conf[0])] + [x for x in sugg if x.lower() != conf[0]]
        return "unknown", sugg[:5], sure
    if "-" in lw or own > 3000:
        return "ok", [], False
    better = [(c, wf[c]) for c in _confusion_variants(lw, 2) if wf.get(c, 0) >= 20 * max(own, 1)]
    if better:
        better.sort(key=lambda x: -x[1])
        sure = own <= 10 and better[0][1] >= 50 * max(own, 1)
        return "suspect", [_match_case(word, c) for c, _ in better[:3]], sure
    return "ok", [], False


def check_text(text: str):
    """[(слово, статус, [варианты])] для неизвестных и подозрительных слов."""
    text = normalize_chars(text)
    out, seen = [], set()
    for m in TOKEN_RE.finditer(text):
        w = m.group(0)
        if w.lower() in seen:
            continue
        seen.add(w.lower())
        st, sugg, _ = word_status(w)
        if st != "ok":
            out.append((w, st, sugg))
    return out


def fix_text(text: str, auto: bool = True, custom: dict | None = None):
    """Нормализует буквы и, если auto, применяет только уверенные исправления."""
    text = normalize_chars(text)
    changes = []
    custom = custom or {}
    if auto:  # выученные фразы: «ремонт тоо» -> «ремонттоо»
        for wrong, (right, _) in learned_fixes().items():
            if " " in wrong:
                pat = re.compile(r"(?<![\w-])" + re.escape(wrong).replace(r"\ ", r"\s+") + r"(?![\w-])", re.I)
                text, n = pat.subn(right, text)
                if n:
                    changes.append((wrong, right, "выучено"))

    def repl(m: re.Match) -> str:
        w = m.group(0)
        lw = w.lower()
        if lw in custom:
            new = _match_case(w, custom[lw])
            changes.append((w, new, "словарь пользователя"))
            return new
        if not auto:
            return w
        st, sugg, sure = word_status(w)
        if st != "ok" and sure and sugg:
            why = ("выучено" if lw in learned_fixes() else
                   "путаница букв" if st == "unknown" else "редкое написание")
            changes.append((w, sugg[0], why))
            return sugg[0]
        return w

    return TOKEN_RE.sub(repl, text), changes


def load_custom(path: str | None) -> dict:
    if not path:
        return {}
    out = {}
    for line in Path(path).read_text(encoding="utf8").splitlines():
        if "\t" in line and not line.startswith("#"):
            a, b = line.split("\t", 1)
            out[a.strip().lower()] = b.strip()
    return out


# ---------------------------------------------------------------- CLI
def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Кыргызский текст: проверка и исправление")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("letters", help="показать алфавит")
    c = sub.add_parser("check", help="найти неизвестные слова")
    c.add_argument("text", nargs="?", help="текст (или --file)")
    c.add_argument("--file")
    c.add_argument("--json", action="store_true")
    a = sub.add_parser("analyze", help="разобрать слово")
    a.add_argument("words", nargs="+")
    f = sub.add_parser("fix", help="исправить .txt/.srt")
    f.add_argument("file")
    f.add_argument("-o", "--out")
    f.add_argument("--no-auto", action="store_true", help="только нормализация букв")
    f.add_argument("--custom", help="TSV: неправильно<TAB>правильно")
    f.add_argument("--report", action="store_true", help="только отчёт")
    args = p.parse_args(argv)

    if args.cmd == "letters":
        print(f"Кыргызский алфавит ({len(ALPHABET)} букв):")
        print(" ".join(ALPHABET))
        print(" ".join(LOWER))
        print("Особые буквы: Ң ң, Ө ө, Ү ү. Долгие гласные пишутся двумя буквами: аа ээ оо өө уу үү ыы.")
        return 0

    if args.cmd == "analyze":
        for w in args.words:
            w = normalize_chars(w)
            r = analyze(w.lower())
            if r is None:
                print(f"{w}: не распознано; варианты: {', '.join(suggest(w)) or '—'}")
            else:
                stem, chain = r
                pos = lexicon().get(stem, "словоформа")
                print(f"{w}: {stem} [{pos}]" + ("".join(" + " + s for s in chain)))
        return 0

    if args.cmd == "check":
        text = Path(args.file).read_text(encoding="utf8") if args.file else (args.text or sys.stdin.read())
        res = check_text(text)
        if args.json:
            print(json.dumps([{"word": w, "status": st, "suggestions": s} for w, st, s in res],
                             ensure_ascii=False, indent=1))
        elif not res:
            print("Все слова распознаны.")
        else:
            for w, st, s in res:
                mark = "?" if st == "unknown" else "!"
                print(f"{mark} {w}  ->  {', '.join(s) if s else 'нет вариантов (имя/новое слово?)'}")
        return 0

    if args.cmd == "fix":
        src = Path(args.file).read_text(encoding="utf-8-sig")
        fixed, changes = fix_text(src, auto=not args.no_auto, custom=load_custom(args.custom))
        for old, new, why in changes:
            print(f"  {old} -> {new}   ({why})", file=sys.stderr)
        left = check_text(fixed)
        if left:
            print("Осталось проверить вручную:", file=sys.stderr)
            for w, st, s in left:
                print(f"  {'?' if st == 'unknown' else '!'} {w} -> {', '.join(s) or '—'}", file=sys.stderr)
        if not args.report:
            out = Path(args.out) if args.out else Path(args.file).with_name(Path(args.file).stem + "_ky" + Path(args.file).suffix)
            out.write_text(fixed, encoding="utf8")
            print(f"Сохранено: {out}", file=sys.stderr)
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
