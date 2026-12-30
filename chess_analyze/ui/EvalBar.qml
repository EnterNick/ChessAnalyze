pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic

Rectangle {
    id: bar
    required property var desk
    readonly property var probe: desk.probe.state
    readonly property bool live: desk.position.study && !!probe.score
    readonly property var wdl: live ? probe.wdl : desk.position.wdl
    readonly property string score: live ? probe.score : desk.position.eval
    readonly property real fraction: wdl.length ? (wdl[0] + wdl[1] / 2) / 1000 : 0.5
    readonly property bool upside: desk.flipped
    color: wdl.length ? Style.ink : "#d7e2eb"
    radius: width / 2
    Accessible.role: Accessible.Indicator
    Accessible.name: "Оценка за белых " + (score || "не рассчитана")
    ToolTip.visible: hover.hovered
    ToolTip.text: score ? "За белых  " + score + "  ·  " + (fraction*100).toFixed(1) + "% ожидаемого результата" :
                          "Пока нет оценки"
    HoverHandler { id: hover }
    Rectangle {
        width: bar.width
        radius: bar.radius
        height: Math.max(0, bar.height * bar.fraction)
        visible: !!bar.wdl.length
        color: "white"
        y: bar.upside ? 0 : bar.height - height
        Behavior on height { enabled: bar.desk.motion; NumberAnimation { duration: 130 } }
    }
    Rectangle {
        anchors.fill: parent
        radius: bar.radius
        color: "transparent"
        border.color: "#52617a94"
    }
    Rectangle { width: parent.width + 2; height: 2; x: -1; y: parent.height / 2 - 1; color: "#7390a9" }
}
