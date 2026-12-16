#!/bin/bash
# Установка навыка kyrgyz-subtitles на Mac (можно запускать повторно — обновит).
#   bash install.sh            навык + плагины AE и DaVinci + команда ky
#   bash install.sh --speech   ещё и распознавание речи (ffmpeg, torch, transformers; ~2 ГБ)
set -e
SRC="$(cd "$(dirname "$0")" && pwd)"
DEST="$HOME/.claude/skills/kyrgyz-subtitles"

echo "1) Навык для Claude Code -> $DEST"
mkdir -p "$DEST"
if [ "$SRC" != "$DEST" ]; then
  # выученное пользователем не затираем
  (cd "$SRC" && tar cf - --exclude './data/learned' --exclude '__pycache__' --exclude '.git' .) | (cd "$DEST" && tar xf -)
  mkdir -p "$DEST/data/learned"
  for f in words.tsv fixes.tsv stems.tsv; do
    [ -f "$DEST/data/learned/$f" ] || cp "$SRC/data/learned/$f" "$DEST/data/learned/$f" 2>/dev/null || true
  done
fi

echo "2) Команда ky"
mkdir -p "$HOME/.local/bin"
cat > "$HOME/.local/bin/ky" <<EOF
#!/bin/bash
exec python3 "$DEST/tools/ky.py" "\$@"
EOF
chmod +x "$HOME/.local/bin/ky"
case ":$PATH:" in *":$HOME/.local/bin:"*) ;; *)
  echo 'export PATH="$HOME/.local/bin:$PATH"' >> "$HOME/.zshrc"
  echo "   добавлено в ~/.zshrc — откройте новое окно Терминала";;
esac

echo "3) After Effects (панель Window -> Kyrgyz_Subtitles.jsx)"
found=0
for ae in /Applications/Adobe\ After\ Effects*/; do
  [ -d "$ae" ] || continue
  panels="$ae/Scripts/ScriptUI Panels"
  if mkdir -p "$panels" 2>/dev/null && cp "$DEST/plugins/after-effects/Kyrgyz_Subtitles.jsx" "$panels/" 2>/dev/null; then
    echo "   -> $panels"; found=1
  else
    echo "   нет прав, выполните:  sudo cp \"$DEST/plugins/after-effects/Kyrgyz_Subtitles.jsx\" \"$panels/\""; found=1
  fi
done
[ $found = 1 ] || echo "   After Effects не найден — пропускаю"

echo "4) DaVinci Resolve (Workspace -> Scripts -> Kyrgyz_Subtitles)"
RES="$HOME/Library/Application Support/Blackmagic Design/DaVinci Resolve/Fusion/Scripts/Utility"
if [ -d "$HOME/Library/Application Support/Blackmagic Design/DaVinci Resolve" ]; then
  mkdir -p "$RES"
  sed "s|^SKILL_DIR = .*|SKILL_DIR = os.environ.get(\"KYRGYZ_SUBTITLES_DIR\", \"$DEST\")|" \
    "$DEST/plugins/davinci-resolve/Kyrgyz_Subtitles.py" > "$RES/Kyrgyz_Subtitles.py"
  echo "   -> $RES"
else
  echo "   DaVinci Resolve не найден — пропускаю"
fi

if [ "$1" = "--speech" ]; then
  echo "5) Распознавание речи"
  command -v brew >/dev/null && { command -v ffmpeg >/dev/null || brew install ffmpeg; } \
    || echo "   поставьте Homebrew (brew.sh), затем: brew install ffmpeg"
  python3 -m pip install --user --upgrade torch transformers accelerate
  if [ "$(uname -m)" = "arm64" ] && command -v brew >/dev/null; then
    command -v uv >/dev/null || brew install uv
    uv tool install gigaam-multilingual-mlx || true
  fi
fi

echo
echo "Готово. Проверка:  ky check \"Биз уйдо отурабыз\""
python3 "$DEST/tools/ky.py" check "Биз уйдо отурабыз" || true
