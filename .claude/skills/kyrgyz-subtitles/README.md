# kyrgyz-subtitles

Навык Claude Code и плагины для кыргызских субтитров: распознавание речи, проверка слов, After Effects, DaVinci Resolve.
Инструкции для Claude лежат в `SKILL.md`.

## Установка
- **Claude Code**: папка уже лежит в `.claude/skills/` этого репозитория, навык подхватывается сам.
  Чтобы он работал во всех проектах, скопируйте папку в `~/.claude/skills/kyrgyz-subtitles`.
- **Проверка текста** (`tools/ky_text.py`): нужен только Python 3.8+.
- **Распознавание речи** (`tools/transcribe.py`): `pip install torch transformers accelerate` и ffmpeg.
  При первом запуске модель (~1,5 ГБ) скачивается с Hugging Face. На Mac M1+: `uv tool install gigaam-multilingual-mlx`, затем `--engine gigaam`.
- **After Effects**: `plugins/after-effects/Kyrgyz_Subtitles.jsx` → в `Scripts/ScriptUI Panels`, затем Window → Kyrgyz_Subtitles.
- **DaVinci Resolve**: `plugins/davinci-resolve/Kyrgyz_Subtitles.py` → в `Fusion/Scripts/Utility`, в начале файла
  укажите `SKILL_DIR`, запуск: Workspace → Scripts.

## Насколько хорошо распознаёт (проверено на корпусе)
| тест | результат |
|---|---|
| основ / словоформ / слов из орфографического словаря | 66 718 / 220 713 / 83 006 |
| редкие реальные словоформы, которых нет в словаре | ~66% распознаны (остальное в основном опечатки корпуса, слипшиеся слова, имена) |
| слова без ө/ү/ң (типичная ошибка ASR) помечены | 96% |
| из них первым предложен правильный вариант | 91% |
| автоисправление выбирает правильное слово / ошибается | 79,5% / 2,1% |
| ложные правки правильных частотных слов | 0,4% |
| всё выученное на ваших правках (`learn.py`) | исправляется автоматически |

100% без контекста невозможно: пары вроде *уй/үй*, *кун/күн* обе правильные. Скрипт помечает такие места (`!`),
решение принимает Claude или человек, а `learn.py` запоминает это решение.

## Обучение
`learn.py compare ролик.asr.srt ролик_final.srt` после каждого ролика, `learn.py word/fix` для правок из чата,
`learn.py dataset` + `finetune.py` для дообучения модели речи на вашем голосе. Выученное лежит в `data/learned/`.

## Источники данных
| файл | источник | лицензия |
|---|---|---|
| основы | [apertium-kir](https://github.com/apertium/apertium-kir) | GPL-3.0 |
| орфографический словарь Карасаева, толковый словарь (1969), основы с частями речи, словоформы | [MasterAlish/kyrgyz_tili](https://github.com/MasterAlish/kyrgyz_tili) | GPL-3.0 |
| частоты словоформ | [kyrgyz-nlp/text-analytics-kyrgyz-keyboard](https://github.com/kyrgyz-nlp/text-analytics-kyrgyz-keyboard) | не указана, уточнить у автора перед публичным распространением |
| тексты новостей | [Akyl-AI/KyrgyzNER](https://github.com/Akyl-AI/KyrgyzNER) | MIT |
| спряжения 100 глаголов | [unimorph/kir](https://github.com/unimorph/kir) | см. репозиторий |
| предложения | Mozilla Common Voice (sentence-collector, ky) | CC0 |

Модели речи: kyrgyz-whisper-medium и AkylAI-STT-small (Apache-2.0), GigaAM-Multilingual MLX (MIT), Meta MMS (CC-BY-NC 4.0).
Список других кыргызских ресурсов: [awesome-kyrgyz-nlp](https://github.com/alexeyev/awesome-kyrgyz-nlp).
