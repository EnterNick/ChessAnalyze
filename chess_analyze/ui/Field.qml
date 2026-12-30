import QtQuick
import QtQuick.Controls.Basic

TextField {
    id: field
    implicitHeight: 42
    leftPadding: 12
    rightPadding: 12
    font.family: Style.family
    font.pixelSize: 14
    color: Style.ink
    placeholderTextColor: "#697d90"
    selectByMouse: true
    selectedTextColor: "white"
    selectionColor: Style.accent
    background: Rectangle {
        radius: 9
        color: field.enabled ? "#fafcfd" : Style.mist
        border.color: field.activeFocus ? Style.accent : "#cbd7e0"
        border.width: field.activeFocus ? 2 : 1
    }
}
