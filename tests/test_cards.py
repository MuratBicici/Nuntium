"""The cards Nuntium shows for the other modules, on Qt's offscreen platform: nothing appears on the screen."""

import json
import os
import subprocess
import sys
import textwrap

from PySide6.QtCore import QRect

from nuntium.cards import cards_area, clean


def test_a_card_keeps_only_what_it_may_show():
    card = clean({"text": 5, "glyph": "時計!", "busy": 1, "secret": "x",
                  "actions": [{"id": "a", "label": "A"}, {"label": "no id"}, "bad", {"id": "b", "label": "B", "strong": True}, {"id": "c"}, {"id": "d"}]})
    assert card == {"text": "5", "glyph": "時計", "icon": "", "busy": True,
                    "actions": [{"id": "a", "label": "A", "strong": False}, {"id": "b", "label": "B", "strong": True}, {"id": "c", "label": "", "strong": False}]}


def test_cards_hang_under_the_top_of_the_screen():
    screen = QRect(0, 36, 1707, 1031)
    assert cards_area(screen, 1) == QRect((1707 - 460) // 2, 42, 460, 98)
    assert cards_area(screen, 3).height() == 3 * 94 + 4
    assert cards_area(screen, 1, "left").left() == 6 and cards_area(screen, 1, "right").right() == 1707 - 6 - 1  # the setting


def test_cards_come_act_and_go(tmp_path):
    script = tmp_path / "offscreen.py"
    script.write_text(textwrap.dedent("""
        import json, time
        from PySide6.QtCore import QObject, QPointF, Qt, qInstallMessageHandler
        from PySide6.QtGui import QGuiApplication
        from PySide6.QtTest import QTest
        app = QGuiApplication([])
        warnings = []
        qInstallMessageHandler(lambda kind, where, text: warnings.append(text))
        from iumkit.i18n import I18n
        from iumkit.theme import Theme
        from nuntium.cards import Cards
        from nuntium.main import HERE

        def events(seconds):
            end = time.monotonic() + seconds
            while time.monotonic() < end:
                app.processEvents()

        def tree(item):
            yield item
            for child in item.childItems():
                yield from tree(child)

        cards = Cards({"theme": Theme(), "i18n": I18n(HERE / "lang", "en")})
        acted = []
        cards.acted.connect(lambda key, action: acted.append([key, action]))
        actions = [{"id": "snooze", "label": "+5 min"}, {"id": "ok", "label": "OK", "strong": True}]
        cards.show("kalendium/timer", {"text": "5 minutes are up", "glyph": "時", "busy": True, "actions": actions})
        cards.show("other/thing", {"text": "Something else", "actions": [{"id": "ok", "label": "OK"}]})
        events(0.8)
        window = cards.window
        named = lambda name: [i for i in tree(window.contentItem()) if i.objectName() == name]
        result = {"shown": window.isVisible(), "height": window.height(), "texts": sorted(i.property("text") for i in named("cardText"))}
        cards.update("kalendium/timer", {"text": "Changed", "busy": False})
        events(0.1)
        result["changed"] = sorted(i.property("text") for i in named("cardText"))
        button = [b for b in named("action snooze")][0]
        QTest.mouseClick(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, button.mapToScene(QPointF(10, 10)).toPoint())
        events(0.6)
        result["acted"] = acted
        result["left"] = cards.keys()
        result["height_after"] = window.height() if cards.window else 0
        for i in range(6):  # more than fit: the oldest go
            cards.show(f"many/{i}", {"text": str(i)})
        events(0.6)
        result["many"] = cards.keys()
        for key in cards.keys():
            cards.withdraw(key)
        events(0.8)
        result["closed"] = cards.window is None
        result["warnings"] = [w for w in warnings if "qml" in w.lower() or "binding" in w.lower()]
        cards.stop()
        print(json.dumps(result, ensure_ascii=False))
    """), encoding="utf-8")
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "IUM_HOME": str(tmp_path / "ium"), "PYTHONIOENCODING": "utf-8"}
    done = subprocess.run([sys.executable, str(script)], env=env, capture_output=True, text=True, encoding="utf-8", timeout=60, check=False)
    assert done.returncode == 0, done.stderr
    result = json.loads(done.stdout.strip().splitlines()[-1])
    assert result["warnings"] == [], result["warnings"]
    assert result["shown"] and result["height"] == 2 * 94 + 4 and result["texts"] == ["5 minutes are up", "Something else"]
    assert result["changed"] == ["Changed", "Something else"]
    assert result["acted"] == [["kalendium/timer", "snooze"]] and result["left"] == ["other/thing"] and result["height_after"] == 98
    assert result["many"] == ["many/2", "many/3", "many/4", "many/5"]
    assert result["closed"]
