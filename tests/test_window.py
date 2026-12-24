"""Nuntium's panel inside a host, on Qt's offscreen platform, with a made-up notification centre: nothing appears, nothing is removed from Windows."""

import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path


def test_the_panel(tmp_path):
    script = tmp_path / "offscreen.py"
    script.write_text(textwrap.dedent("""
        import json, sys, time
        from PySide6.QtCore import QPointF, Qt, qInstallMessageHandler
        from PySide6.QtGui import QGuiApplication
        from PySide6.QtTest import QTest
        app = QGuiApplication([])
        warnings = []
        qInstallMessageHandler(lambda kind, where, text: warnings.append(text))
        sys.path.insert(0, sys.argv[1])
        from fake import FakeCenter, NoPictures, note
        from iumkit.theme import Theme
        import iumkit.outside
        iumkit.outside.OutsideClicks.start = lambda self: None  # it reads the real mouse: a click on the real screen would close this window
        from nuntium.main import Nuntium

        class Host:
            theme = Theme()

        def events(seconds):
            end = time.monotonic() + seconds
            while time.monotonic() < end:
                app.processEvents()

        def tree(item):
            yield item
            for child in item.childItems():
                yield from tree(child)

        center = FakeCenter([note(1, "D", "Discord", "Kaan", "akşam giriyor muyuz?", ago=70), note(2, "D", "Discord", "Kaan", "yeni AE2", ago=400),
                             note(3, "S", "Steam " + "çok uzun bir ad " * 8, "İndirme tamamlandı", ago=5400)])
        module = Nuntium(app, host=Host(), source=lambda: center, pictures=NoPictures())
        module.handle("show")
        events(1.4)
        root = module.window.root()
        window = root.window()
        named = lambda name: [i for i in tree(root) if i.objectName() == name and i.isVisible()]
        click = lambda item, button=Qt.MouseButton.LeftButton: QTest.mouseClick(window, button, Qt.KeyboardModifier.NoModifier,
                                                                                 item.mapToScene(QPointF(item.width() / 2, item.height() / 2)).toPoint())
        result = {"groups": len(named("group")), "cards": len(named("noteCard")), "count": named("count")[0].childItems()[0].property("text")}

        click(named("groupToggle")[0])  # Discord opens
        events(1.0)
        result["open_cards"] = len(named("noteCard"))
        steam = next(n for n in named("groupName") if n.property("text").startswith("Steam"))
        tools = steam.parentItem().childItems()[-1]
        result["name_ends_before_the_tools"] = steam.property("truncated") and steam.x() + steam.width() <= tools.x()
        card = lambda key: next(c for c in named("noteCard") if c.parentItem().property("key") == key)
        click(card("note:2"), Qt.MouseButton.MiddleButton)  # the second Discord card slides away
        events(0.8)
        click(named("quietButton")[0])
        events(0.5)
        result["quiet"] = center.quiet_on
        click(card("note:1"))  # opens it; the panel closes
        events(0.8)
        result["done"] = center.done
        result["closed"] = not module.window.isVisible()
        result["warnings"] = [w for w in warnings if "qml" in w.lower() or "binding" in w.lower()]
        module.stop()
        print(json.dumps(result, ensure_ascii=False))
    """), encoding="utf-8")
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "IUM_HOME": str(tmp_path / "ium"), "PYTHONIOENCODING": "utf-8"}
    done = subprocess.run([sys.executable, str(script), str(Path(__file__).parent)], env=env, capture_output=True, text=True, encoding="utf-8", timeout=90, check=False)
    assert done.returncode == 0, done.stderr
    result = json.loads(done.stdout.strip().splitlines()[-1])
    assert result["warnings"] == [], result["warnings"]
    assert result["groups"] == 2 and result["cards"] == 2 and result["count"] == "3", result
    assert result["open_cards"] == 3, result
    assert result["name_ends_before_the_tools"], result
    assert result["quiet"]
    assert result["done"] == [["remove", [2]], ["open", 1], ["remove", [1]]], result
    assert result["closed"]
