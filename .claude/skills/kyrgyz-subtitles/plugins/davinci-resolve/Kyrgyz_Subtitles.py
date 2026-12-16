#!/usr/bin/env python3
"""Kyrgyz Subtitles для DaVinci Resolve.

Исправляет кыргызский SRT (буквы ң/ө/ү, латиница вместо кириллицы, частые ошибки
распознавания) и импортирует его в Media Pool текущего проекта, затем пытается
положить на таймлайн как субтитры.

Установка — скопируйте ВСЮ папку kyrgyz-subtitles (нужны tools/ и data/) куда угодно,
а этот файл — в папку скриптов Resolve:
  macOS:   ~/Library/Application Support/Blackmagic Design/DaVinci Resolve/Fusion/Scripts/Utility/
  Windows: %APPDATA%\\Blackmagic Design\\DaVinci Resolve\\Support\\Fusion\\Scripts\\Utility\\
и укажите путь к папке в SKILL_DIR ниже (или в переменной окружения KYRGYZ_SUBTITLES_DIR).
Запуск: Workspace -> Scripts -> Kyrgyz_Subtitles.

Можно запускать и вне Resolve (Resolve должен быть открыт, в настройках
Preferences -> General -> External scripting using = Local):
  python3 Kyrgyz_Subtitles.py путь/к/файлу.srt
"""
import os
import sys
from pathlib import Path

# Путь к папке навыка kyrgyz-subtitles (где лежат tools/ и data/)
SKILL_DIR = os.environ.get("KYRGYZ_SUBTITLES_DIR", "")


def _find_skill_dir():
    cands = [SKILL_DIR] if SKILL_DIR else []
    try:
        cands.append(str(Path(__file__).resolve().parents[2]))  # запуск из папки навыка
    except NameError:
        pass
    cands += [str(Path.home() / d) for d in ("kyrgyz-subtitles", "Desktop/kyrgyz-subtitles",
                                             ".claude/skills/kyrgyz-subtitles")]
    for c in cands:
        if c and (Path(c) / "tools" / "ky_text.py").exists():
            return Path(c)
    return None


def _get_resolve():
    try:
        return app.GetResolve()  # noqa: F821 — внутри Resolve объект app уже есть
    except NameError:
        pass
    try:
        import DaVinciResolveScript as dvr
    except ImportError:
        mods = {
            "darwin": "/Library/Application Support/Blackmagic Design/DaVinci Resolve/Developer/Scripting/Modules",
            "win32": os.path.expandvars(r"%PROGRAMDATA%\Blackmagic Design\DaVinci Resolve\Support\Developer\Scripting\Modules"),
        }.get(sys.platform, "/opt/resolve/Developer/Scripting/Modules")
        sys.path.append(mods)
        try:
            import DaVinciResolveScript as dvr
        except ImportError:
            return None
    return dvr.scriptapp("Resolve")


def _ask_file():
    if len(sys.argv) > 1 and sys.argv[1].lower().endswith(".srt"):
        return sys.argv[1]
    try:  # диалог Fusion (есть внутри Resolve)
        f = fusion.RequestFile()  # noqa: F821
        if f:
            return f
    except Exception:
        pass
    try:
        import tkinter as tk
        from tkinter import filedialog
        root = tk.Tk(); root.withdraw()
        return filedialog.askopenfilename(title="Кыргызский SRT", filetypes=[("SRT", "*.srt")])
    except Exception:
        return None


def main():
    skill = _find_skill_dir()
    if not skill:
        print("Не найдена папка kyrgyz-subtitles. Укажите SKILL_DIR в начале скрипта.")
        return
    sys.path.insert(0, str(skill / "tools"))
    import ky_text

    src = _ask_file()
    if not src:
        print("Файл не выбран.")
        return
    src = Path(src)
    fixed, changes = ky_text.fix_text(src.read_text(encoding="utf-8-sig"))
    out = src.with_name(src.stem + "_ky.srt")
    out.write_text(fixed, encoding="utf-8")
    print(f"Исправлено слов: {len(changes)}")
    for old, new, why in changes:
        print(f"  {old} -> {new} ({why})")
    for w, st, sugg in ky_text.check_text(fixed):
        print(f"  {'?' if st == 'unknown' else '!'} проверьте: {w} -> {', '.join(sugg) or '—'}")

    resolve = _get_resolve()
    if not resolve:
        print(f"Resolve не найден. Исправленный файл: {out}")
        return
    project = resolve.GetProjectManager().GetCurrentProject()
    pool = project.GetMediaPool()
    items = pool.ImportMedia([str(out)])
    if not items:
        print(f"Не удалось импортировать {out}. Перетащите его в Media Pool вручную.")
        return
    print(f"Импортировано в Media Pool: {out.name}")
    timeline = project.GetCurrentTimeline()
    if timeline:
        ok = pool.AppendToTimeline(items)
        if ok:
            print("Субтитры добавлены на таймлайн.")
        else:
            print("Перетащите субтитры из Media Pool на таймлайн (API не всегда добавляет их сам).")


main()
