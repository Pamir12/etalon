# kyrgyz-subtitles

Навык Claude Code и плагины для кыргызских субтитров: распознавание речи, проверка слов, After Effects, DaVinci Resolve.
Инструкции для Claude лежат в `SKILL.md`.

## Установка
- **Claude Code**: папка уже лежит в `.claude/skills/` этого репозитория, навык подхватывается сам.
  Чтобы он работал во всех проектах, скопируйте папку в `~/.claude/skills/kyrgyz-subtitles`.
- **Проверка текста** (`tools/ky_text.py`): нужен только Python 3.8+.
- **Распознавание речи** (`tools/transcribe.py`): `pip install torch transformers accelerate` и ffmpeg.
  При первом запуске модель MMS (~4 ГБ) скачивается с Hugging Face.
- **After Effects**: `plugins/after-effects/Kyrgyz_Subtitles.jsx` → в `Scripts/ScriptUI Panels`, затем Window → Kyrgyz_Subtitles.
- **DaVinci Resolve**: `plugins/davinci-resolve/Kyrgyz_Subtitles.py` → в `Fusion/Scripts/Utility`, в начале файла
  укажите `SKILL_DIR`, запуск: Workspace → Scripts.

## Насколько хорошо распознаёт (проверено на корпусе)
| тест | результат |
|---|---|
| словоформ в словаре | 126 502 (+ 13 024 основы) |
| редкие реальные словоформы, которых нет в словаре, распознаны разбором по суффиксам | ~62% (остальное в основном имена, русские слова и слипшиеся опечатки) |
| слова без ө/ү/ң (типичная ошибка ASR) помечены как ошибка | 96% |
| из них первым предложен правильный вариант | 90% |
| автоисправление выбирает правильное слово / ошибается | 77% / 2,5% |
| ложные правки правильных частотных слов | 0,4% |

100% без контекста невозможно: пары вроде *уй/үй*, *кун/күн* обе правильные, выбор зависит от смысла.
Поэтому скрипт помечает такие места (`!`), а решение принимает Claude или человек.

## Источники данных
- `data/lexicon.tsv`: основы из [apertium-kir](https://github.com/apertium/apertium-kir), лицензия GPL-3.0.
- `data/wordforms.tsv`: частотный список из [kyrgyz-nlp/text-analytics-kyrgyz-keyboard](https://github.com/kyrgyz-nlp/text-analytics-kyrgyz-keyboard)
  (`word_freq.tsv`, коммит 5cb1841). В репозитории нет файла лицензии, поэтому перед публичным распространением уточните условия у автора.
- Модель речи: [Meta MMS](https://huggingface.co/facebook/mms-1b-all), лицензия CC-BY-NC 4.0 (некоммерческая;
  для коммерческих роликов используйте другую модель через `--model` или облачный сервис).
