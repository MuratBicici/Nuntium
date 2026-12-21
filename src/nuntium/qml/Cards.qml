import QtQuick
import QtQuick.Window
import Ium

// Cards for the other modules, at the top of the screen, one under another. They do not take the focus from what you are doing.
Window {
    id: cardsWindow
    objectName: "cards"
    property var model: null
    readonly property var c: theme.colors
    flags: Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus
    color: "transparent"
    title: "Nuntium"

    component Button: Rectangle {
        id: button
        property string text
        property bool strong: false
        signal pressed()
        width: label.implicitWidth + 30; height: 40; radius: mouse.containsMouse ? 13 : 20
        color: strong ? (mouse.containsMouse ? cardsWindow.c.accent2 : cardsWindow.c.accent) : (mouse.containsMouse ? cardsWindow.c.hover : cardsWindow.c.surface)
        Behavior on radius { NumberAnimation { duration: 200 } }
        Behavior on color { ColorAnimation { duration: 150 } }
        Label { id: label; anchors.centerIn: parent; text: button.text; font.pixelSize: 13; color: button.strong ? cardsWindow.c.base : cardsWindow.c.text }
        MouseArea { id: mouse; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: button.pressed() }
    }

    Column {
        x: 2; y: 2; width: parent.width - 4; spacing: 8
        Repeater {
            model: cardsWindow.model
            Item {
                id: slot
                required property string key
                required property string text
                required property string glyph
                required property string icon
                required property bool busy
                required property var actions
                required property bool leaving
                property real shown: 0
                objectName: "card " + key
                width: parent.width; height: 86
                Component.onCompleted: arriving.start()
                onLeavingChanged: if (leaving) { arriving.stop(); away.start() }
                NumberAnimation { id: arriving; target: slot; property: "shown"; to: 1; duration: 620; easing.type: Easing.OutBack; easing.overshoot: 1.1 }
                SequentialAnimation {
                    id: away
                    NumberAnimation { target: slot; property: "shown"; to: 0; duration: 240; easing.type: Easing.InCubic }
                    ScriptAction { script: cards.gone(slot.key) }
                }
                Rectangle {
                    objectName: "cardFace"
                    width: parent.width; height: 86; radius: 26
                    y: -(1 - slot.shown) * 70; opacity: Math.min(1, slot.shown * 1.4)
                    color: cardsWindow.c.base; border { width: 1; color: cardsWindow.c.border }
                    Rectangle {
                        id: mark
                        x: 18; anchors.verticalCenter: parent.verticalCenter; width: 48; height: 48; radius: 24; color: cardsWindow.c.accent
                        Text {
                            anchors.centerIn: parent; visible: !slot.icon; text: slot.glyph || "•"; color: cardsWindow.c.base
                            font { family: "Yu Gothic UI"; pixelSize: 23; weight: Font.Bold }
                        }
                        Image { anchors.centerIn: parent; visible: slot.icon !== ""; width: 28; height: 28; source: slot.icon; sourceSize: Qt.size(64, 64); mipmap: true }
                        SequentialAnimation on scale {
                            running: slot.busy; loops: Animation.Infinite
                            onRunningChanged: if (!running) mark.scale = 1
                            NumberAnimation { to: 1.1; duration: 420; easing.type: Easing.InOutSine }
                            NumberAnimation { to: 1; duration: 420; easing.type: Easing.InOutSine }
                        }
                    }
                    Label {
                        objectName: "cardText"
                        anchors { left: mark.right; leftMargin: 14; right: buttons.left; rightMargin: 10; verticalCenter: parent.verticalCenter }
                        wrapMode: Text.WordWrap; maximumLineCount: 2; elide: Text.ElideRight; text: slot.text; font { pixelSize: 15; weight: Font.Bold }
                    }
                    Row {
                        id: buttons
                        spacing: 8
                        anchors { right: parent.right; rightMargin: 18; verticalCenter: parent.verticalCenter }
                        Repeater {
                            model: slot.actions
                            Button {
                                required property var modelData
                                objectName: "action " + modelData.id
                                text: modelData.label; strong: modelData.strong
                                onPressed: if (!slot.leaving) cards.press(slot.key, modelData.id)
                            }
                        }
                    }
                }
            }
        }
    }
}
