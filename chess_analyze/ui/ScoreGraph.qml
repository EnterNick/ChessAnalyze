pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

Rectangle {
    id: graph
    required property var desk
    readonly property var points: desk.timeline.graph
    readonly property bool ready: points.some(p => p.value !== null && p.value !== undefined)
    readonly property int selected: desk.position.ply
    readonly property real limit: Math.min(10, Math.max(2, Math.ceil(
        points.reduce((m, p) => p.numeric ? Math.max(m, Math.abs(p.value)) : m, 0))))
    readonly property real spacing: plot.width / Math.max(1, points.length - 1)
    readonly property int cursor: hover.containsMouse ? Math.min(points.length - 1, Math.max(0,
                                 Math.round(hover.mouseX / spacing))) : selected
    readonly property var point: points[cursor] || {}
    function percentage(value) {
        return (value / 10).toFixed(1).replace(".", ",") + "%"
    }
    function yOf(p) {
        return plot.height / 2 * (1 - 0.92 * Math.max(-1, Math.min(1, p.value / limit)))
    }

    objectName: "scoreGraph"
    color: Style.paper
    radius: 12
    Accessible.role: Accessible.Chart
    Accessible.name: "Оценка за белых. " + point.title + " " + point.score
    RowLayout {
        id: labels
        x: 14
        height: 34
        width: parent.width - 28
        spacing: 6
        LabelText {
            text: "Ход партии"
            color: Style.secondary
            font.pixelSize: 13
            font.weight: Font.Medium
            Layout.fillWidth: true
        }
        LabelText {
            visible: !!graph.point.wdl?.length && graph.width >= 460
            text: visible ? "В " + graph.percentage(graph.point.wdl[0]) +
                "   Н " + graph.percentage(graph.point.wdl[1]) +
                "   П " + graph.percentage(graph.point.wdl[2]) : ""
            font.pixelSize: 12
            Layout.rightMargin: 8
            color: Style.secondary
            HoverHandler { id: wdlHover }
            ToolTip.visible: wdlHover.hovered
            ToolTip.text: "Победа, ничья, поражение белых по модели Stockfish"
        }
        LabelText {
            visible: graph.ready
            text: graph.point.title || ""
            color: Style.secondary
            font.pixelSize: 13
        }
        LabelText {
            visible: graph.ready
            text: graph.point.score || "—"
            font.pixelSize: 15
            font.weight: Font.Bold
        }
    }
    LabelText {
        anchors.centerIn: plot
        width: plot.width
        text: "График появится после начала разбора"
        horizontalAlignment: Text.AlignHCenter
        font.pixelSize: 13
        color: Style.secondary
        visible: !graph.ready
    }
    LabelText {
        visible: graph.ready
        x: 10
        y: plot.y + (plot.height - height) / 2
        text: "0"
        font.pixelSize: 11
        color: Style.secondary
    }
    Item {
        id: plot
        x: 25
        width: graph.width - x - 15
        y: labels.height
        height: graph.height - y - 10
        visible: graph.ready
        Rectangle { y: parent.height / 2; width: parent.width; height: 1; color: "#a7bacc" }
        Canvas {
            id: drawing
            anchors.fill: parent
            property var points: graph.points
            onPointsChanged: requestPaint()
            onWidthChanged: requestPaint()
            onHeightChanged: requestPaint()
            onPaint: {
                const ctx = getContext("2d")
                ctx.clearRect(0,0,width,height)
                ctx.lineWidth = 2.2
                ctx.lineJoin = "round"
                ctx.strokeStyle = "#335c7f"
                ctx.fillStyle = "#d9e8f3"
                let start = -1
                for (let i=0; i<=points.length; i++) {
                    if (i === points.length || !points[i].score) {
                        if (start >= 0) {
                            ctx.stroke()
                            ctx.lineTo(graph.spacing * (i-1), height / 2)
                            ctx.lineTo(graph.spacing * start, height / 2)
                            ctx.closePath()
                            ctx.fill()
                            start = -1
                        }
                    } else {
                        const x = graph.spacing * i, y = graph.yOf(points[i])
                        if (start === -1) {
                            start = i
                            ctx.beginPath()
                            ctx.moveTo(x, y)
                        } else ctx.lineTo(x, y)
                    }
                }
            }
        }
        Repeater {
            model: hover.containsMouse ? [graph.selected, graph.cursor] : [graph.selected]
            delegate: Item {
                required property int modelData
                required property int index
                readonly property var sample: graph.points[modelData]
                x: graph.spacing * modelData
                width: 1
                height: plot.height
                Rectangle {
                    anchors.fill: parent
                    color: parent.index === 0 ? Style.accent : "#66839c"
                }
                Rectangle {
                    visible: !!parent.sample && !!parent.sample.score
                    width: 11; height: 11; radius: 6
                    x: -5
                    y: parent.sample ? graph.yOf(parent.sample) - 5 : 0
                    color: parent.index === 0 ? Style.accent : "#66839c"
                    border.color: "white"; border.width: 2
                }
            }
        }
        MouseArea {
            id: hover
            objectName: "graphSeek"
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            ToolTip.visible: containsMouse && graph.width < 460 && !!graph.point.wdl?.length
            ToolTip.delay: 440
            ToolTip.text: graph.point.wdl?.length ? "Белые   " + graph.percentage(graph.point.wdl[0]) +
                "    Ничья   " + graph.percentage(graph.point.wdl[1]) +
                "    Чёрные   " + graph.percentage(graph.point.wdl[2]) : ""
            onPressed: graph.desk.select(graph.cursor)
            onPositionChanged: if (pressed && graph.selected !== graph.cursor) graph.desk.select(graph.cursor)
        }
    }
}
