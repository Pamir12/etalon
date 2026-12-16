/*  Kyrgyz Subtitles — панель для After Effects (стиль «Эталон»)
    ---------------------------------------------------------------
    Установка: скопируйте файл в
      macOS:   /Applications/Adobe After Effects <версия>/Scripts/ScriptUI Panels/
      Windows: C:\Program Files\Adobe\Adobe After Effects <версия>\Support Files\Scripts\ScriptUI Panels\
    Перезапустите AE -> меню Window -> Kyrgyz_Subtitles.jsx
    (или File -> Scripts -> Run Script File… для разового запуска).

    Что умеет:
      1. Импорт SRT -> слои «SUB 1…N» в активной композиции (Inter Tight Bold 60, y=1420,
         белый, мягкая тень, перенос ~22 символа).
      2. Исправляет буквы: латиница вместо кириллицы, ӊ/ҥ -> ң, ѳ/ö -> ө, γ/ü -> ү,
         казахские ғ/қ/ұ/һ/і -> г/к/у/х/и.
      3. «Исправить буквы» в выделенных текстовых слоях.
      4. Экспорт SUB-слоёв обратно в SRT (для проверки орфографии через ky_text.py / Claude).
      5. Проверка шрифта: есть ли в нём Ң Ө Ү.
    Без system.callSystem и без обхода дисков — AE не зависает.
*/
(function KyrgyzSubtitles(thisObj) {
    var STYLE = {
        font: "InterTight-Bold",
        size: 60,
        tracking: -15,
        y: 1420,
        chars: 22,
        color: [1, 1, 1],
        shadowOpacity: 178.5,   // 70% (в скриптах шкала 0..255)
        shadowSoftness: 40
    };

    var CHAR_FIX = {
        "a": "\u0430", "c": "\u0441", "e": "\u0435", "o": "\u043E", "p": "\u0440", "x": "\u0445", "y": "\u0443", "k": "\u043A",
        "A": "\u0410", "B": "\u0412", "C": "\u0421", "E": "\u0415", "H": "\u041D", "K": "\u041A", "M": "\u041C",
        "O": "\u041E", "P": "\u0420", "T": "\u0422", "X": "\u0425", "Y": "\u0423",
        "\u04CA": "\u04A3", "\u04C9": "\u04A2", "\u04C8": "\u04A3", "\u04C7": "\u04A2", "\u04A5": "\u04A3", "\u04A4": "\u04A2", "\u014B": "\u04A3", "\u014A": "\u04A2",
        "\u0473": "\u04E9", "\u0472": "\u04E8", "\u0275": "\u04E9", "\u019F": "\u04E8", "\u00F6": "\u04E9", "\u00D6": "\u04E8",
        "\u00FC": "\u04AF", "\u00DC": "\u04AE", "\u03B3": "\u04AF", "\u04B1": "\u0443", "\u04B0": "\u0423",
        "\u0493": "\u0433", "\u0492": "\u0413", "\u049B": "\u043A", "\u049A": "\u041A", "\u04BB": "\u0445", "\u04BA": "\u0425",
        "\u0456": "\u0438", "\u0406": "\u0418", "\u04D9": "\u044D", "\u04D8": "\u042D"
    };

    function isCyr(ch) { var c = ch.charCodeAt(0); return c >= 0x0400 && c <= 0x04FF; }

    // Меняем похожие символы только в словах, где уже есть кириллица (бренды на латинице не трогаем)
    function fixLetters(text) {
        return text.replace(/[^\s.,!?…:;"'«»()\-—–\d]+/g, function (w) {
            var hasCyr = false, i;
            for (i = 0; i < w.length; i++) { if (isCyr(w.charAt(i))) { hasCyr = true; break; } }
            if (!hasCyr) return w;
            var out = "";
            for (i = 0; i < w.length; i++) {
                var ch = w.charAt(i);
                out += CHAR_FIX.hasOwnProperty(ch) ? CHAR_FIX[ch] : ch;
            }
            return out;
        });
    }

    function wrap(text, n) {
        text = text.replace(/\s+/g, " ").replace(/^\s+|\s+$/g, "");
        if (text.length <= n) return text;
        var words = text.split(" "), best = text, bestCost = 1e9;
        for (var i = 1; i < words.length; i++) {
            var a = words.slice(0, i).join(" "), b = words.slice(i).join(" ");
            var cost = Math.abs(a.length - b.length) + (Math.max(a.length, b.length) > n ? 100 : 0);
            if (cost < bestCost) { bestCost = cost; best = a + "\r" + b; }
        }
        return best;
    }

    function readFile(f) {
        f.encoding = "UTF-8";
        if (!f.open("r")) throw new Error("Не открыть файл: " + f.fsName);
        var s = f.read(); f.close();
        return s.replace(/^\uFEFF/, "");
    }

    function parseTime(t) {
        var m = t.match(/(\d+):(\d+):(\d+)[,.](\d+)/);
        if (!m) return 0;
        return (+m[1]) * 3600 + (+m[2]) * 60 + (+m[3]) + (+m[4]) / Math.pow(10, m[4].length);
    }

    function parseSRT(s) {
        var blocks = s.replace(/\r\n?/g, "\n").split(/\n\s*\n/), out = [];
        for (var i = 0; i < blocks.length; i++) {
            var lines = blocks[i].replace(/^\s+|\s+$/g, "").split("\n");
            for (var j = 0; j < lines.length; j++) {
                if (lines[j].indexOf("-->") > -1) {
                    var p = lines[j].split("-->");
                    var text = lines.slice(j + 1).join(" ").replace(/<[^>]+>/g, "");
                    if (text) out.push({ start: parseTime(p[0]), end: parseTime(p[1]), text: text });
                    break;
                }
            }
        }
        return out;
    }

    function pad(n, l) { var s = "" + n; while (s.length < l) s = "0" + s; return s; }
    function fmt(t) {
        var ms = Math.round(t * 1000), h = Math.floor(ms / 3600000); ms -= h * 3600000;
        var m = Math.floor(ms / 60000); ms -= m * 60000;
        var s = Math.floor(ms / 1000); ms -= s * 1000;
        return pad(h, 2) + ":" + pad(m, 2) + ":" + pad(s, 2) + "," + pad(ms, 3);
    }

    function activeComp() {
        var c = app.project.activeItem;
        if (!(c && c instanceof CompItem)) throw new Error("Откройте композицию (активируйте таймлайн).");
        return c;
    }

    function styleLayer(layer, comp, text) {
        var prop = layer.property("Source Text"), doc = prop.value;
        doc.resetCharStyle(); doc.resetParagraphStyle();
        doc.text = text;
        doc.font = STYLE.font;
        doc.fontSize = STYLE.size;
        doc.fillColor = STYLE.color;
        doc.applyFill = true; doc.applyStroke = false;
        doc.tracking = STYLE.tracking;
        doc.justification = ParagraphJustification.CENTER_JUSTIFY;
        try { doc.leading = STYLE.size; doc.autoLeading = false; } catch (e) {}
        prop.setValue(doc);
        layer.property("Position").setValue([comp.width / 2, STYLE.y * comp.height / 1920]);
        var fx = layer.property("Effects").addProperty("ADBE Drop Shadow");
        fx.property("ADBE Drop Shadow-0002").setValue(STYLE.shadowOpacity);
        fx.property("ADBE Drop Shadow-0004").setValue(0);
        fx.property("ADBE Drop Shadow-0005").setValue(STYLE.shadowSoftness);
    }

    function importSRT(file, offset) {
        var subs = parseSRT(readFile(file));
        if (!subs.length) throw new Error("В файле нет субтитров.");
        var comp = activeComp(), fixed = 0;
        app.beginUndoGroup("Kyrgyz SRT -> SUB");
        for (var i = 0; i < subs.length; i++) {
            var s = subs[i], clean = fixLetters(s.text);
            if (clean !== s.text) fixed++;
            var layer = comp.layers.addText(" ");
            layer.name = "SUB " + (i + 1);
            styleLayer(layer, comp, wrap(clean, STYLE.chars));
            layer.inPoint = offset + s.start;
            layer.outPoint = offset + s.end;
        }
        app.endUndoGroup();
        return subs.length + " титров добавлено, буквы исправлены в " + fixed + ".";
    }

    function fixSelected() {
        var comp = activeComp(), n = 0, sel = comp.selectedLayers;
        if (!sel.length) throw new Error("Выделите текстовые слои.");
        app.beginUndoGroup("Kyrgyz: исправить буквы");
        for (var i = 0; i < sel.length; i++) {
            var st = sel[i].property("Source Text");
            if (!st) continue;
            if (st.numKeys > 0) {
                for (var k = 1; k <= st.numKeys; k++) {
                    var d = st.keyValue(k), t = fixLetters(d.text);
                    if (t !== d.text) { d.text = t; st.setValueAtKey(k, d); n++; }
                }
            } else {
                var doc = st.value, t2 = fixLetters(doc.text);
                if (t2 !== doc.text) { doc.text = t2; st.setValue(doc); n++; }
            }
        }
        app.endUndoGroup();
        return "Исправлено слоёв: " + n;
    }

    function exportSRT(file) {
        var comp = activeComp(), subs = [];
        for (var i = 1; i <= comp.numLayers; i++) {
            var L = comp.layer(i);
            if (/^SUB \d+$/.test(L.name) && L.property("Source Text")) {
                subs.push({ start: L.inPoint, end: L.outPoint,
                            text: String(L.property("Source Text").value.text).replace(/\r/g, "\n") });
            }
        }
        subs.sort(function (a, b) { return a.start - b.start; });
        var out = "";
        for (var j = 0; j < subs.length; j++)
            out += (j + 1) + "\n" + fmt(subs[j].start) + " --> " + fmt(subs[j].end) + "\n" + subs[j].text + "\n\n";
        file.encoding = "UTF-8";
        file.open("w"); file.write(out); file.close();
        return subs.length + " титров -> " + file.fsName;
    }

    function checkFont() {
        var comp = activeComp();
        var layer = comp.layers.addText("ҢӨҮ ңөү");
        var doc = layer.property("Source Text").value;
        doc.font = STYLE.font; layer.property("Source Text").setValue(doc);
        var used = layer.property("Source Text").value.font;
        layer.remove();
        return used === STYLE.font
            ? "Шрифт " + used + " найден. Проверьте глазами, что Ң Ө Ү не заменяются квадратами."
            : "Шрифт " + STYLE.font + " не найден (AE подставил " + used + "). Установите Inter Tight.";
    }

    // ---------------------------------------------------------------- UI
    var win = (thisObj instanceof Panel) ? thisObj
        : new Window("palette", "Kyrgyz Subtitles", undefined, { resizeable: true });
    win.orientation = "column"; win.alignChildren = ["fill", "top"]; win.spacing = 6; win.margins = 10;

    var gPath = win.add("group"); gPath.orientation = "row"; gPath.alignChildren = ["fill", "center"];
    var path = gPath.add("edittext", undefined, ""); path.characters = 28;
    path.helpTip = "Путь к .srt (можно вставить)";
    var browse = gPath.add("button", undefined, "…"); browse.preferredSize = [28, 24];

    var gOff = win.add("group"); gOff.add("statictext", undefined, "Сдвиг, с:");
    var off = gOff.add("edittext", undefined, "0"); off.characters = 6;
    gOff.add("statictext", undefined, "Символов в строке:");
    var chars = gOff.add("edittext", undefined, String(STYLE.chars)); chars.characters = 4;

    var bImport = win.add("button", undefined, "Импорт SRT -> SUB-слои");
    var bFix = win.add("button", undefined, "Исправить буквы в выделенных слоях");
    var bExport = win.add("button", undefined, "Экспорт SUB-слоёв в SRT");
    var bFont = win.add("button", undefined, "Проверить шрифт (Ң Ө Ү)");
    var status = win.add("statictext", undefined, "Готово.", { multiline: true });
    status.preferredSize = [260, 44];

    function run(fn) {
        try { status.text = fn(); } catch (e) { status.text = "Ошибка: " + e.message; }
    }

    browse.onClick = function () {
        var f = File.openDialog("Выберите SRT", "*.srt");
        if (f) path.text = f.fsName;
    };
    bImport.onClick = function () {
        run(function () {
            var f = new File(path.text);
            if (!f.exists) throw new Error("Файл не найден. Укажите путь к .srt");
            STYLE.chars = parseInt(chars.text, 10) || 22;
            return importSRT(f, parseFloat(off.text) || 0);
        });
    };
    bFix.onClick = function () { run(fixSelected); };
    bExport.onClick = function () {
        run(function () {
            var f = File.saveDialog("Сохранить SRT", "*.srt");
            if (!f) return "Отменено.";
            return exportSRT(f);
        });
    };
    bFont.onClick = function () { run(checkFont); };

    if (win instanceof Window) { win.center(); win.show(); } else { win.layout.layout(true); }
})(this);
