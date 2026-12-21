"""Nuntium's bell on the bar, inside a host, on Qt's offscreen platform, with a made-up notification centre."""

import json
import os
import subprocess
import sys
import textwrap
from pathlib import Path

from iumkit.manifest import Manifest

from nuntium.main import HERE


def test_manifest_brings_the_bell():
    manifest = Manifest.load(HERE / "module.json")
    assert [(p.id, p.capsule) for p in manifest.bar] == [("bell", "right")]
    assert all((HERE / p.qml).is_file() for p in manifest.bar)


def test_the_bell_counts_and_opens_the_panel(tmp_path):
    script = tmp_path / "offscreen.py"
    script.write_text(textwrap.dedent("""
        import json, sys, time
        from pathlib import Path
        import iumkit
        from PySide6.QtCore import Property, QObject, QPointF, Qt, QUrl, qInstallMessageHandler
        from PySide6.QtGui import QGuiApplication
        from PySide6.QtQml import QQmlComponent, QQmlContext, QQmlEngine
        from PySide6.QtQuick import QQuickWindow
        from PySide6.QtTest import QTest
        app = QGuiApplication([])
        warnings = []
        qInstallMessageHandler(lambda kind, where, text: warnings.append(text))
        sys.path.insert(0, sys.argv[1])
        from fake import FakeCenter, NoPictures, note
        from iumkit.theme import Theme
        from nuntium.main import HERE, Nuntium

        class Host:
            theme = Theme()

        class Bar(QObject):
            height = Property(int, lambda self: 28, constant=True)

        def events(seconds):
            end = time.monotonic() + seconds
            while time.monotonic() < end:
                app.processEvents()

        center = FakeCenter([note(1, "D", "Discord", "Kaan"), note(2, "S", "Steam", "Done")])
        host, bar = Host(), Bar()
        module = Nuntium(app, host=host, source=lambda: center, pictures=NoPictures())
        opened = []
        module.open_at = lambda command, anchor: opened.append(command)
        engine = QQmlEngine()
        engine.addImportPath(str(Path(iumkit.__file__).parent / "qml"))
        context = QQmlContext(engine.rootContext())
        for name, value in {**module.piece_context(), "bar": bar}.items():
            context.setContextProperty(name, value)
        component = QQmlComponent(engine, QUrl.fromLocalFile(str(HERE / module.manifest.bar[0].qml)))
        piece = component.create(context)
        if piece is None:
            raise SystemExit(component.errorString())
        window = QQuickWindow()
        window.resize(200, 36)
        piece.setParentItem(window.contentItem())
        events(0.8)
        badge = next(k for k in piece.findChildren(QObject) if k.objectName() == "count")
        result = {"count": badge.childItems()[0].property("text"), "badge": badge.isVisible(), "width": piece.implicitWidth()}
        center.quiet_on = True  # switched on in Windows
        events(5)
        result["quiet_hides_badge"] = not badge.isVisible()
        QTest.mouseClick(window, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, piece.mapToScene(QPointF(8, 14)).toPoint())
        result["opened"] = opened
        result["warnings"] = [w for w in warnings if "qml" in w.lower()]
        module.stop()
        print(json.dumps(result))
    """), encoding="utf-8")
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "IUM_HOME": str(tmp_path / "ium"), "PYTHONIOENCODING": "utf-8"}
    done = subprocess.run([sys.executable, str(script), str(Path(__file__).parent)], env=env, capture_output=True, text=True, encoding="utf-8", timeout=60, check=False)
    assert done.returncode == 0, done.stderr
    result = json.loads(done.stdout.strip().splitlines()[-1])
    assert result["warnings"] == [], result
    assert result["count"] == "2" and result["badge"] and result["width"] > 30, result
    assert result["quiet_hides_badge"] and result["opened"] == ["show"]
