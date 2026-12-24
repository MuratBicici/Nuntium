import QtQuick
import Ium

// Nuntium's bar piece: a bell with the number of notifications, a moon while Do Not Disturb is on. A click opens the panel.
Item {
    id: bell
    objectName: "nuntiumBell"
    readonly property color ink: hover.hovered ? theme.colors.accent : inbox.quiet ? theme.colors.muted : theme.colors.text
    readonly property string path: inbox.quiet ? "M19.5 14.2 A7.8 7.8 0 1 1 9.8 4.5 A6.2 6.2 0 0 0 19.5 14.2 Z"
                                               : "M12 4 C8.7 4 6.75 6.5 6.75 9.75 V12.5 C6.75 14.4 5.9 15.8 4.75 17 H19.25 C18.1 15.8 17.25 14.4 17.25 12.5 V9.75 C17.25 6.5 15.3 4 12 4 Z M12 2.6 V4 M10.25 19.6 A1.9 1.9 0 0 0 13.75 19.6"
    implicitWidth: glyph.x + glyph.width + (badge.visible ? 4 + badge.width + 6 : 3)  // ink 6 px in from either edge, as in the pieces beside it
    height: bar.height
    clip: true  // the number appears as the piece grows, not past its end
    Behavior on implicitWidth { NumberAnimation { duration: 200; easing.type: Easing.OutCubic } }
    HoverHandler { id: hover }
    Crisp {
        id: glyph
        x: 3; anchors.verticalCenter: parent.verticalCenter
        size: 17
        source: "data:image/svg+xml;utf8," + encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path d="' + bell.path
            + '" fill="none" stroke="' + String(Qt.rgba(bell.ink.r, bell.ink.g, bell.ink.b, 1)) + '" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>')
        scale: mouse.pressed ? 0.88 : 1
        Behavior on scale { NumberAnimation { duration: 120; easing.type: Easing.OutCubic } }
    }
    Rectangle {  // how many: shows up when there is any
        id: badge
        objectName: "count"
        anchors { left: glyph.right; leftMargin: 4; verticalCenter: parent.verticalCenter }
        visible: settings.values.count && inbox.count > 0 && !inbox.quiet
        width: Math.max(18, number.implicitWidth + 10); height: 18; radius: 9
        readonly property color tint: theme.colors.accent  // the theme's colours come as text: made a colour here, or it draws black
        color: Qt.rgba(tint.r, tint.g, tint.b, 0.22)
        Label { id: number; anchors.centerIn: parent; text: inbox.count > 99 ? "99+" : inbox.count; font.pixelSize: 11; color: theme.colors.accent }
    }
    MouseArea {
        id: mouse
        anchors.fill: parent
        cursorShape: Qt.PointingHandCursor
        onClicked: {
            const p = bell.mapToGlobal(0, 0)
            module.open("show", p.x, p.y, bell.width, bell.height)
        }
    }
}
