# kyrgyz-subtitles

Навык Claude Code и плагины для кыргызских субтитров: распознавание речи, проверка и исправление слов
с учётом контекста, обучение на ваших правках, After Effects и DaVinci Resolve. Инструкции для Claude — `SKILL.md`.

## Установка (Mac)
```
bash install.sh            # навык в ~/.claude/skills, команда ky, панель AE, скрипт DaVinci
bash install.sh --speech   # плюс распознавание речи: ffmpeg, torch, transformers, GigaAM (Mac M1+)
```
Повторный запуск обновляет навык и не трогает выученное (`data/learned/`).
- **After Effects:** Window → Kyrgyz_Subtitles.jsx.
- **DaVinci Resolve:** Workspace → Scripts → Kyrgyz_Subtitles. Нужен Python 3 с python.org.

## Каждый день
```
ky ролик.mp4                                  # видео -> ролик.srt + список слов на проверку
ky check ролик.srt                            # ? неизвестно, ! подозрительно
ky learn ролик.asr.srt ролик_final.srt        # после монтажа: навык учится на правках
ky teach Нурбек NP / ky teach уй үй           # научить слову или исправлению
```

## Точность
Проверка на 400 предложениях TED, которые не входили в словари. В них искусственно убраны ө/ү/ң, как это делают модели распознавания и люди без кыргызской раскладки.

| | результат |
|---|---|
| ошибки исправлены автоматически | 65% |
| исправлены или помечены для проверки | 86% |
| правильные слова изменены по ошибке | 0,2% (часть из них — опечатки в самом TED) |
| отдельные слова без ө/ү/ң помечены / первый вариант верный | 91% / 89% |
| редкие реальные словоформы, которых нет в словарях, распознаны | 73% |

Оставшееся — неоднозначные места: уй/үй, кун/күн, -н/-ң (его/твой). Их решает Claude по смыслу фразы, а `ky teach` запоминает решение.

## Объём данных
| | |
|---|---|
| основ слов (с частью речи) | 84 163 (из них 23 038 имён и названий) |
| слов, подтверждённых словарями | 111 437 |
| словоформ с частотой | 482 887 |
| пар соседних слов (контекст) | 608 982 |
| слов текста, по которым считались частоты | 12,8 млн |

## Источники
| источник | что взято | лицензия |
|---|---|---|
| [MasterAlish/kyrgyz_tili](https://github.com/MasterAlish/kyrgyz_tili) | орфографический словарь Карасаева, толковый словарь 1969, основы с частями речи | GPL-3.0 |
| [apertium-kir](https://github.com/apertium/apertium-kir) | основы с частями речи | GPL-3.0 |
| [UD Kyrgyz KTMU, TueCL](https://github.com/UniversalDependencies) | размеченные предложения, леммы | CC-BY-SA 4.0 |
| [unimorph/kir](https://github.com/unimorph/kir) | спряжения 100 глаголов | см. репозиторий |
| [CUNY-CL/wikipron](https://github.com/CUNY-CL/wikipron) | слова из Викисловаря | CC-BY-SA (Wiktionary) |
| [Loctor-agar/kyrgyzstan_names](https://github.com/Loctor-agar/kyrgyzstan_names) | 18 тыс. имён | не указана |
| Кыргызская Википедия (дамп 2023-06, через TensorFlow Datasets) | 9,8 млн слов текста | CC-BY-SA 3.0 |
| Кыргызская Библия ([Arclud/KyrgyzBible](https://github.com/Arclud/KyrgyzBible)) | частоты слов | перевод защищён авторским правом, взяты только частоты |
| Тафсир Корана на кыргызском ([saparaliev/quran-ky](https://github.com/saparaliev/quran-ky)) | частоты слов | не указана |
| [tesseract-ocr/langdata_lstm](https://github.com/tesseract-ocr/langdata_lstm), langdata | список слов и обучающий текст | Apache-2.0 |
| [kyrgyz-nlp/text-analytics-kyrgyz-keyboard](https://github.com/kyrgyz-nlp/text-analytics-kyrgyz-keyboard) | частоты словоформ | не указана |
| [Akyl-AI/KyrgyzNER](https://github.com/Akyl-AI/KyrgyzNER) | тексты новостей | MIT |
| TED Talks ([TED-Multilingual-Parallel-Corpus](https://github.com/ajinkyakulkarni14/TED-Multilingual-Parallel-Corpus)) | расшифровки речи | CC BY-NC-ND (TED) |
| [RHVoice](https://github.com/RHVoice/RHVoice) | текст для кыргызского голоса | см. репозиторий |
| [jany-latyn](https://github.com/qylymcom/jany-latyn) sample-texts | фольклор (CC0), Конституция, гимн, официальные тексты | CC0 / общественное достояние |
| [FineWeb-2](https://github.com/huggingface/fineweb-2), [heliport](https://github.com/ZJaume/heliport), HPLT, Common Voice | списки частых слов, примеры | ODC-By / CC0 / см. репозитории |

**Что из этого следует для лицензий.** Словари содержат слова и частоты, а не сами тексты. Но часть источников под GPL-3.0 и CC-BY-SA, у некоторых лицензия не указана. Для личной работы это не мешает. Перед публичным распространением навыка уточните условия.

**Модели речи:**
- kyrgyz-whisper-medium и AkylAI-STT-small — Apache-2.0;
- GigaAM-Multilingual MLX — MIT;
- Meta MMS — CC-BY-NC 4.0, только некоммерческое использование.

## Пересборка словарей
Склонируйте источники в одну папку (имена папок указаны в `tools/build_data.py`), затем:
```
python3 tools/build_data.py ПАПКА --holdout ted       # с отложенным TED для честной проверки
python3 -m unittest discover -s tests
```
