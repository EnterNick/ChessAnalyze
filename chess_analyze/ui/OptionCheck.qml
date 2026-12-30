pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic

CheckBox {
    id: control
    padding: 2
    spacing: 9
    hoverEnabled: true
    implicitHeight: Math.max(32, contentItem.implicitHeight + 4)
    font.family: Style.family
    font.pixelSize: 13
    Accessible.name: text
    indicator: Rectangle {
        width: 19; height: 19; radius: 5
        x: control.padding
        y: Math.round((control.height - height) / 2)
        color: !control.enabled ? Style.line : control.checked ? Style.accent : Style.paper
        border.color: control.visualFocus ? Style.focus : control.checked ? color : "#9baebe"
        border.width: control.visualFocus ? 2 : 1
        LabelText {
            anchors.centerIn: parent
            visible: control.checked
            text: "✓"; font.pixelSize: 14; font.weight: Font.Bold
            color: control.enabled ? "white" : Style.secondary
        }
    }
    contentItem: LabelText {
        leftPadding: control.indicator.width + control.spacing
        text: control.text
        font: control.font
        color: !control.enabled ? Style.secondary : control.hovered ? Style.accent : Style.ink
    }
    HoverHandler { cursorShape: control.enabled ? Qt.PointingHandCursor : Qt.ArrowCursor }
}
