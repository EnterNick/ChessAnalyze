import QtQuick

Rectangle {
    id: badge
    required property var grade
    property int size: 22
    property bool inlineMark: false
    property bool inverted: false
    readonly property color ink: grade?.color || Style.secondary
    readonly property bool quiet: ["best", "excellent", "good", "forced", "pending", "missing"].includes(grade?.key)
    implicitWidth: size
    implicitHeight: size
    radius: Math.round(size * 0.27)
    color: inverted || (inlineMark && quiet) ? "transparent" : Qt.tint(Style.paper, Qt.rgba(ink.r, ink.g, ink.b, 0.11))
    Accessible.role: Accessible.StaticText
    Accessible.name: (grade?.title || "") + (grade?.status === "confirmed" ? ", подтверждено" : "")
    LabelText {
        anchors.centerIn: parent
        color: badge.inverted ? "white" : badge.ink
        font.pixelSize: Math.round(badge.size * (text.length > 1 ? 0.5 : 0.65))
        font.weight: Font.Bold
        text: badge.grade?.sign || ""
    }
}
