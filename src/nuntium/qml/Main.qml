import QtQuick
import QtQuick.Effects
import Ium

// Nuntium: the notifications of Windows, grouped by app, in a panel along the right edge, or the left one when the bell is on that side of the bar.
Item {
    id: root
    readonly property var t: i18n.t
    readonly property var c: theme.colors
    property string panel: ""                 // "" or "settings"
    property bool active: false
    property bool fromLeft: false             // at the left edge of the screen (main.py, `place`): everything comes from there
    readonly property int side: fromLeft ? -1 : 1
    property real shown: 0
    property real arrival: 0
    property real now: Date.now() / 1000

    function faded(hex, a) { const q = Qt.color(hex); return Qt.rgba(q.r, q.g, q.b, a) }
    function fill(text, name, value) { return text.replace("{" + name + "}", value) }
    function ago(seconds) {  // how long ago, in a few letters
        const gap = now - seconds, then = new Date(seconds * 1000), today = new Date(now * 1000)
        if (gap < 60) return t.now
        if (gap < 3600) return fill(t.minutes_ago, "n", Math.floor(gap / 60))
        if (then.toDateString() === today.toDateString()) return Qt.formatTime(then, "HH:mm")
        today.setDate(today.getDate() - 1)
        if (then.toDateString() === today.toDateString()) return fill(t.yesterday, "time", Qt.formatTime(then, "HH:mm"))
        return then.toLocaleDateString(Qt.locale(i18n.language), "d MMM")
    }
    function late(i) { const k = Math.max(0, Math.min(1, (arrival - i * 0.05) / 0.62)); return Math.pow(1 - k, 4) }

    // --- called by the window ---
    function prepare() {
        closing.stop(); shown = 0; arrival = 0; panel = ""; active = true; now = Date.now() / 1000
        list.positionViewAtBeginning(); forceActiveFocus(); opening.restart()
    }
    function dismiss() { if (!active) return; active = false; opening.stop(); closing.restart() }
    function focusLost() { if (active && shown > 0.9) dismiss() }

    ParallelAnimation {
        id: opening
        NumberAnimation { target: root; property: "shown"; to: 1; duration: 460; easing.type: Easing.OutQuint }
        NumberAnimation { target: root; property: "arrival"; from: 0; to: 1; duration: 900 }
    }
    SequentialAnimation {
        id: closing
        NumberAnimation { target: root; property: "shown"; to: 0; duration: 260; easing.type: Easing.InCubic }
        ScriptAction { script: nuntium.closed() }
    }
    Timer { interval: 15000; repeat: true; running: root.active; onTriggered: root.now = Date.now() / 1000 }

    // A line drawing from a path, as SVG: sharp at every scale
    component Glyph: Crisp {
        property string path
        property color ink: root.c.text
        size: 16
        source: !path ? "" : "data:image/svg+xml;utf8," + encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path d="' + path
            + '" fill="none" stroke="' + String(Qt.rgba(ink.r, ink.g, ink.b, 1)) + '" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>')
    }
    // A picture with round corners
    component Picture: Item {
        id: picture
        property alias source: image.source
        property real corner: 10
        Image { id: image; anchors.fill: parent; fillMode: Image.PreserveAspectCrop; asynchronous: true; visible: false; sourceSize.width: Math.ceil(width * Screen.devicePixelRatio) }
        Rectangle { id: mask; anchors.fill: parent; radius: picture.corner; visible: false; layer.enabled: true; layer.smooth: true }
        MultiEffect {
            anchors.fill: parent; source: image; maskEnabled: true; maskSource: mask; maskThresholdMin: 0.5; maskSpreadAtMin: 1.0
            opacity: image.status === Image.Ready ? 1 : 0
            Behavior on opacity { NumberAnimation { duration: 180 } }
        }
    }
    component Button: Rectangle {
        id: button
        property string path: ""
        property string icon: ""              // one of the engine's, as in every other module
        property string text: ""
        property bool lit: false
        signal pressed()
        width: (text ? label.implicitWidth + 16 : 0) + 38; height: 38; radius: mouse.containsMouse ? 12 : 19
        color: lit ? (mouse.containsMouse ? root.c.accent2 : root.c.accent) : (mouse.containsMouse ? root.c.hover : root.c.surface)
        scale: mouse.pressed ? 0.94 : 1
        Behavior on radius { NumberAnimation { duration: 200 } }
        Behavior on color { ColorAnimation { duration: 160 } }
        Behavior on scale { NumberAnimation { duration: 200; easing.type: Easing.OutBack } }
        Glyph { x: button.text ? 12 : (parent.width - width) / 2; anchors.verticalCenter: parent.verticalCenter; path: button.path; ink: button.lit ? root.c.base : root.c.text }
        Label { id: label; x: 38; anchors.verticalCenter: parent.verticalCenter; visible: button.text !== ""; text: button.text; font.pixelSize: 13; color: button.lit ? root.c.base : root.c.text }
        Icon { id: sign; anchors { centerIn: parent; alignWhenCentered: false } visible: name !== ""; name: button.icon; size: 18; color: root.c.text }
        MouseArea { id: mouse; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: button.pressed(); onContainsMouseChanged: if (button.icon) sign.turn(containsMouse) }
    }
    readonly property var paths: ({
        bell: "M12 4 C8.7 4 6.75 6.5 6.75 9.75 V12.5 C6.75 14.4 5.9 15.8 4.75 17 H19.25 C18.1 15.8 17.25 14.4 17.25 12.5 V9.75 C17.25 6.5 15.3 4 12 4 Z M12 2.6 V4 M10.25 19.6 A1.9 1.9 0 0 0 13.75 19.6",
        quiet: "M19.5 14.2 A7.8 7.8 0 1 1 9.8 4.5 A6.2 6.2 0 0 0 19.5 14.2 Z",
        clear: "M4.5 7 H19.5 M9.5 7 V4.5 H14.5 V7 M6.5 7 L7.5 19.5 H16.5 L17.5 7",
        close: "M7 7 L17 17 M17 7 L7 17", down: "M6 9.5 L12 15.5 L18 9.5"
    })

    MouseArea { anchors.fill: parent; onClicked: root.dismiss() }
    Rectangle {
        id: card
        objectName: "card"
        x: (root.fromLeft ? 10 : root.width - 10 - width) + (1 - root.shown) * (width + 30) * root.side
        y: 8; width: root.width - 20; height: root.height - 18
        radius: 26; border { width: 1; color: root.c.border }
        gradient: Gradient {
            GradientStop { position: 0; color: Qt.tint(root.c.base, root.faded(root.c.accent, theme.light ? 0.035 : 0.13)) }
            GradientStop { position: 0.35; color: root.c.base }
        }
        MouseArea { anchors.fill: parent; onClicked: root.forceActiveFocus() }

        Item {  // ---------- the list ----------
            anchors.fill: parent
            opacity: root.panel ? 0 : 1; visible: opacity > 0
            Behavior on opacity { NumberAnimation { duration: 160 } }

            Item {
                id: top
                x: 20; y: 16; width: parent.width - 36; height: 92
                transform: Translate { x: root.late(0) * 110 * root.side }
                opacity: 1 - root.late(0)
                Label { id: title; text: root.t.title; font { pixelSize: 25; weight: Font.Bold } }
                Rectangle {
                    objectName: "count"
                    anchors { left: title.right; leftMargin: 10; verticalCenter: title.verticalCenter }
                    width: Math.max(26, countText.implicitWidth + 16); height: 24; radius: 12; color: root.faded(root.c.accent, 0.22); scale: inbox.count ? 1 : 0
                    Behavior on scale { NumberAnimation { duration: 220; easing.type: Easing.OutBack } }
                    Label { id: countText; anchors.centerIn: parent; text: inbox.count; font.pixelSize: 12; color: root.c.accent }
                }
                Button { objectName: "settingsButton"; anchors { right: parent.right; verticalCenter: title.verticalCenter } icon: "settings"; onPressed: root.panel = "settings" }
                Row {
                    y: 48; spacing: 8
                    Button { objectName: "quietButton"; path: inbox.quiet ? root.paths.quiet : root.paths.bell; text: root.t.quiet; lit: inbox.quiet; onPressed: inbox.setQuiet(!inbox.quiet) }
                    Button {
                        objectName: "clearButton"; path: root.paths.clear; text: root.t.clear; onPressed: inbox.clear()
                        opacity: inbox.count ? 1 : 0; visible: opacity > 0
                        Behavior on opacity { NumberAnimation { duration: 160 } }
                    }
                }
            }

            Column {  // nothing to show
                objectName: "nothing"
                anchors.centerIn: parent; spacing: 6
                opacity: inbox.ready && !inbox.count ? 1 - root.late(3) : 0; visible: opacity > 0
                Behavior on opacity { enabled: root.arrival === 1; NumberAnimation { duration: 300 } }
                Text {
                    anchors.horizontalCenter: parent.horizontalCenter; visible: !inbox.message; text: "静"
                    color: root.faded(root.c.accent, 0.55); font { family: "Yu Gothic UI"; pixelSize: 84; weight: Font.Bold }
                }
                Label { width: 300; horizontalAlignment: Text.AlignHCenter; wrapMode: Text.Wrap; dim: true; font.pixelSize: 13; text: inbox.message || root.t.nothing }
            }

            Edges { flick: list; x: list.x + list.inset; width: list.width - 13 }  // as wide as the cards: at the card's edge it would stick out of the round corner
            ListView {
                id: list
                objectName: "list"
                anchors { left: parent.left; right: parent.right; top: top.bottom; topMargin: 8; bottom: parent.bottom; bottomMargin: 14; leftMargin: root.fromLeft ? 1 : 14; rightMargin: root.fromLeft ? 14 : 1 }  // to the card's edge on the side of the screen's, so nothing coming in or sliding away is cut before it
                readonly property real inset: root.fromLeft ? 13 : 0   // where the cards begin
                clip: true; boundsBehavior: Flickable.StopAtBounds; cacheBuffer: 400
                model: inbox.rows
                add: Transition {
                    enabled: root.arrival === 1
                    NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 220 }
                    NumberAnimation { property: "scale"; from: 0.94; to: 1; duration: 260; easing.type: Easing.OutCubic }
                }
                remove: Transition { NumberAnimation { property: "opacity"; to: 0; duration: 150 } }
                displaced: Transition {
                    NumberAnimation { property: "y"; duration: 280; easing.type: Easing.OutCubic }
                    NumberAnimation { properties: "opacity,scale"; to: 1; duration: 160 }
                }
                move: Transition {
                    NumberAnimation { property: "y"; duration: 280; easing.type: Easing.OutCubic }
                    NumberAnimation { properties: "opacity,scale"; to: 1; duration: 160 }  // one that was still coming in
                }

                delegate: Item {
                    id: row
                    required property int index
                    required property var model
                    readonly property string key: model.key
                    readonly property bool group: model.kind === "group"
                    readonly property bool stacked: !group && model.count > 1  // the top card of a closed group
                    objectName: model.kind
                    width: list.width - 13; height: group ? 40 : note.height + (stacked ? 16 : 8)
                    transform: Translate { x: list.inset + root.late(Math.min(8, row.index) * 0.7 + 1.4) * 110 * root.side }  // one after another
                    opacity: 1 - root.late(Math.min(8, row.index) * 0.7 + 1.4)

                    Item {  // --- the app's header ---
                        anchors.fill: parent; visible: row.group
                        Crisp { id: appIcon; x: 6; y: 12; size: 20; source: row.model.icon }
                        Glyph { anchors.centerIn: appIcon; visible: !appIcon.painted; path: root.paths.bell; ink: root.c.accent }
                        Label {
                            objectName: "groupName"
                            anchors { left: appIcon.right; leftMargin: 9; verticalCenter: appIcon.verticalCenter }
                            width: Math.min(implicitWidth, tools.x - x - (row.model.count > 1 ? 0 : 6)); elide: Text.ElideRight; text: row.model.name; dim: true; font.pixelSize: 13
                        }
                        Row {
                            id: tools; objectName: "groupTools"
                            anchors { right: parent.right; rightMargin: 4; verticalCenter: appIcon.verticalCenter }
                            spacing: 4
                            Rectangle {
                                objectName: "groupToggle"
                                visible: row.model.count > 1; width: toggleText.implicitWidth + 38; height: 26; radius: 13
                                color: toggleMouse.containsMouse ? root.c.hover : root.faded(root.c.hover, 0)
                                Behavior on color { ColorAnimation { duration: 140 } }
                                Label { id: toggleText; x: 12; anchors.verticalCenter: parent.verticalCenter; font.pixelSize: 12; color: root.c.accent
                                        text: row.model.expanded ? root.t.collapse : root.fill(root.t.n_notes, "n", row.model.count) }
                                Glyph {
                                    anchors { right: parent.right; rightMargin: 8; verticalCenter: parent.verticalCenter }
                                    path: root.paths.down; size: 13; ink: root.c.accent; rotation: row.model.expanded ? 180 : 0
                                    Behavior on rotation { NumberAnimation { duration: 240; easing.type: Easing.OutCubic } }
                                }
                                MouseArea { id: toggleMouse; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: inbox.toggleGroup(row.model.app) }
                            }
                            Rectangle {
                                objectName: "groupClose"
                                width: 26; height: 26; radius: 13; color: closeMouse.containsMouse ? root.c.hover : root.faded(root.c.hover, 0)
                                Glyph { anchors.centerIn: parent; path: root.paths.close; size: 14; ink: closeMouse.containsMouse ? root.c.text : root.c.muted }
                                MouseArea { id: closeMouse; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: inbox.removeGroup(row.model.app) }
                            }
                        }
                    }

                    Rectangle {  // the edge of the cards behind
                        visible: row.stacked; x: 14; width: parent.width - 28; y: note.height - 22; height: 30; radius: 16
                        color: Qt.tint(root.c.base, root.faded(root.c.surface, 0.65))
                    }

                    Rectangle {  // --- one notification ---
                        id: note
                        objectName: "noteCard"
                        visible: !row.group
                        property real slide: 0
                        readonly property real gone: Math.min(1, Math.abs(slide) / width)
                        x: slide; width: parent.width; height: inside.height + 24
                        radius: noteMouse.pressed ? 24 : noteMouse.containsMouse ? 21 : 17; opacity: 1 - gone * 0.9
                        color: noteMouse.containsMouse ? root.c.hover : root.c.surface
                        Behavior on radius { NumberAnimation { duration: 180 } }
                        Behavior on color { ColorAnimation { duration: 150 } }
                        Behavior on height { enabled: root.arrival === 1; NumberAnimation { duration: 200; easing.type: Easing.OutCubic } }
                        NumberAnimation { id: back; target: note; property: "slide"; to: 0; duration: 320; easing.type: Easing.OutBack; easing.overshoot: 0.9 }
                        SequentialAnimation {
                            id: away
                            property real side: 1
                            NumberAnimation { target: note; property: "slide"; to: away.side * note.width * 1.1; duration: 190; easing.type: Easing.OutCubic }
                            ScriptAction { script: inbox.remove(row.model.key) }
                        }
                        MouseArea {
                            id: noteMouse
                            anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; preventStealing: true
                            acceptedButtons: Qt.LeftButton | Qt.MiddleButton
                            property real startX: 0
                            property bool dragged: false
                            onPressed: e => { back.stop(); startX = mapToItem(list, e.x, 0).x - note.slide; dragged = false }
                            onPositionChanged: e => {
                                if (!pressed) return
                                const moved = mapToItem(list, e.x, 0).x - startX
                                if (dragged || Math.abs(moved) > 8) { dragged = true; note.slide = moved }
                            }
                            onReleased: if (dragged) { if (Math.abs(note.slide) > note.width * 0.28) { away.side = Math.sign(note.slide); away.restart() } else back.restart() }
                            onCanceled: back.restart()
                            onClicked: e => {
                                if (dragged) return
                                if (e.button === Qt.MiddleButton) { away.side = root.side; away.restart(); return }
                                if (row.stacked) inbox.toggleGroup(row.model.app)
                                else { inbox.open(row.model.key); root.dismiss() }
                            }
                        }
                        Column {
                            id: inside
                            x: 14; y: 12; width: parent.width - 28; spacing: 10
                            Row {
                                width: parent.width; spacing: 12
                                Picture {
                                    visible: row.model.logo !== ""; width: visible ? 42 : 0; height: visible ? 42 : 0
                                    corner: row.model.round ? 21 : 10; source: row.model.logo
                                }
                                Column {
                                    width: parent.width - (row.model.logo !== "" ? 54 : 0); spacing: 2
                                    Item {
                                        width: parent.width; height: noteTitle.implicitHeight
                                        Label { id: noteTitle; width: parent.width - when.implicitWidth - 10; elide: Text.ElideRight; text: row.model.title; font.pixelSize: 14 }
                                        Label { id: when; anchors { right: parent.right; baseline: noteTitle.baseline } text: row.group ? "" : root.ago(row.model.time); dim: true; font.pixelSize: 11; font.weight: Font.Normal }
                                    }
                                    Label {
                                        width: parent.width; visible: text !== ""; text: row.model.body; wrapMode: Text.Wrap; elide: Text.ElideRight
                                        maximumLineCount: noteMouse.containsMouse && !row.stacked ? 12 : 3; dim: true; font.pixelSize: 13; font.weight: Font.Normal; lineHeight: 1.08
                                    }
                                }
                            }
                            Picture {
                                visible: row.model.image !== "" && !row.stacked; width: parent.width; height: visible ? 150 : 0; corner: 12
                                source: visible ? row.model.image : ""
                            }
                        }
                    }
                }
            }
        }

        SettingsPage {  // ---------- settings ----------
            id: settingsPage
            objectName: "settingsPage"
            x: 20; y: 16; width: parent.width - 40; height: parent.height - 32; settingsCorner: 18
            opacity: root.panel ? 1 : 0; visible: opacity > 0
            Behavior on opacity { NumberAnimation { duration: 160 } }
            onBack: { root.panel = ""; root.forceActiveFocus() }
            SettingsGroup {
                visible: system.hosted  // the bell and the other modules are there only inside a host
                title: root.t.title
                SettingSwitch { key: "count"; text: root.t.bell_count }
                SettingChoice { key: "cards"; text: root.t.cards_place; hint: root.t.cards_hint; options: ["left", "center", "right"].map(k => ({ id: k, name: root.t["place_" + k] })) }
            }
        }
    }

    focus: true
    Keys.onEscapePressed: { if (panel) { panel = ""; forceActiveFocus() } else dismiss() }
    Keys.onDeletePressed: inbox.clear()
}
