import QtQuick
import QtQuick.Controls.Basic

Button {
    id: control
    property string symbol: ""
    property string tip: ""
    property string tone: "ghost"
    property bool compact: false
    property color foreground: !enabled ? "#8191a1"
        : tone === "primary" || tone === "danger" ? "white"
        : tone === "accent" || checked ? Style.accent : tone === "alert" ? Style.warn : Style.ink

    implicitHeight: compact ? 32 : 40
    implicitWidth: text ? implicitContentWidth + leftPadding + rightPadding : implicitHeight
    padding: 0
    leftPadding: text ? (compact ? 10 : 14) : 0
    rightPadding: leftPadding
    spacing: 8
    hoverEnabled: true
    icon.source: symbol ? Style.image(symbol) : ""
    icon.width: compact ? 17 : 19
    icon.height: compact ? 17 : 19
    icon.color: foreground
    palette.buttonText: foreground
    palette.highlightedText: foreground
    palette.brightText: foreground
    font.family: Style.family
    font.pixelSize: compact ? 13 : 14
    font.weight: Font.DemiBold
    Accessible.name: text || tip
    ToolTip.visible: hovered && !!tip && enabled
    ToolTip.delay: 600
    ToolTip.text: tip
    HoverHandler { cursorShape: control.enabled ? Qt.PointingHandCursor : Qt.ArrowCursor }

    background: Rectangle {
        radius: 9
        color: {
            if (!control.enabled) return control.tone === "primary" ? Style.line : "transparent"
            if (control.tone === "primary") return control.down || control.hovered ? Style.hover : Style.accent
            if (control.tone === "danger") return control.hovered ? "#8c351c" : "#b84627"
            if (control.tone === "alert") return control.hovered ? "#f8ddc1" : Style.peach
            if (control.tone === "accent" || control.checked)
                return control.hovered ? "#c9e9df" : Style.hint
            if (control.down) return Style.line
            if (control.hovered) return "#e8eef3"
            return control.tone === "outline" ? "white" : "transparent"
        }
        border.width: control.visualFocus ? 2 : control.tone === "outline" ? 1 : 0
        border.color: control.visualFocus ? Style.focus : "#ced9e2"
    }
}
