pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

Item {
    id: table
    required property var desk
    readonly property var pos: desk.position
    readonly property var forks: desk.study.forks
    readonly property var rows: desk.timeline.rows

    function reveal() {
        const current = pos.ply
        if (current === 0) {
            moves.positionViewAtBeginning()
            return
        }
        const idx = rows.findIndex(row => row.w?.index === current || row.b?.index === current)
        if (idx >= 0) moves.positionViewAtIndex(idx, ListView.Contain)
    }
    property int currentPly: pos.ply
    onCurrentPlyChanged: Qt.callLater(reveal)
    onHeightChanged: Qt.callLater(reveal)
    Component.onCompleted: Qt.callLater(reveal)

    component HalfMove: Button {
        id: half
        required property var dataPoint
        readonly property bool fork: !!dataPoint && table.forks.includes(dataPoint.index - 1)
        readonly property bool selected: !!dataPoint && dataPoint.index === table.pos.ply
        readonly property bool graded: !!dataPoint?.grade && !!table.desk.reports.active && table.desk.categories
        readonly property bool numeric: dataPoint?.loss !== null && dataPoint?.loss !== undefined
        readonly property string extra: dataPoint?.mate || (numeric && dataPoint.loss > 0
            ? "−" + Style.number(dataPoint.loss) : numeric ? "0" : "")
        Layout.fillWidth: true
        Layout.preferredWidth: 120
        Layout.fillHeight: true
        flat: true
        padding: 0
        hoverEnabled: true
        enabled: !!dataPoint
        focusPolicy: selected || (table.pos.ply === 0 && dataPoint?.index === 1) ? Qt.StrongFocus : Qt.ClickFocus
        objectName: "move_" + (dataPoint?.index ?? -1)
        Accessible.name: dataPoint ? (fork ? "Есть варианты. " : "") + dataPoint.san + (graded ? ", " + dataPoint.grade.title : "") + (numeric ? ", потеря " + Style.number(dataPoint.loss) : "") : ""
        Accessible.checked: selected
        onClicked: table.desk.select(dataPoint.index)
        background: Rectangle {
            radius: 7
            color: half.selected ? Style.accent : half.hovered && half.enabled ? "#e5f1f0" : "transparent"
            border.width: half.visualFocus ? 2 : 0
            border.color: Style.focus
        }
        contentItem: RowLayout {
            spacing: 3
            GradeBadge {
                visible: half.graded
                Layout.leftMargin: 5
                grade: half.dataPoint?.grade || ({})
                size: 19
                inlineMark: true
                inverted: half.selected
            }
            Item {
                visible: half.fork
                Layout.leftMargin: half.graded ? 0 : 7
                Layout.preferredWidth: 12; Layout.preferredHeight: 16
                readonly property color ink: half.selected ? "white" : Style.accent
                Rectangle { x: 2; y: 1; width: 2; height: 14; radius: 1; color: parent.ink }
                Rectangle { x: 3; y: 7; width: 7; height: 2; radius: 1; color: parent.ink }
                Rectangle { x: 8; y: 2; width: 2; height: 6; radius: 1; color: parent.ink }
            }
            LabelText {
                Layout.leftMargin: half.fork || half.graded ? 2 : 9
                Layout.fillWidth: true
                font.pixelSize: 14
                font.weight: half.selected ? Font.Bold : Font.Medium
                color: half.selected ? "white" : Style.ink
                text: half.dataPoint?.san || ""
            }
            LabelText {
                Layout.rightMargin: 9
                Layout.preferredWidth: implicitWidth
                visible: !!text && (!half.graded || half.width > 145 || !half.fork)
                font.pixelSize: 12
                font.weight: half.dataPoint?.loss >= 5 ? Font.DemiBold : Font.Normal
                text: half.extra
                color: half.selected ? "#e5fffb" : half.dataPoint?.loss >= 5 || half.dataPoint?.mate
                    ? Style.warn : Style.secondary
            }
        }
        ToolTip.visible: hovered && (fork || numeric || graded)
        ToolTip.delay: 450
        ToolTip.text: (graded ? dataPoint.grade.title + ". " : "") + (fork ? "Есть свои варианты. " : "") + (numeric ? "Потеря " + Style.number(dataPoint?.loss) + " п.п." : "")
        HoverHandler { cursorShape: half.enabled ? Qt.PointingHandCursor : Qt.ArrowCursor }
    }

    RowLayout {
        id: heading
        x: 8
        width: parent.width - 19
        height: 30
        spacing: 3
        LabelText {
            text: "№"
            color: Style.secondary
            font.pixelSize: 12
            horizontalAlignment: Text.AlignHCenter
            Layout.preferredWidth: 38
        }
        Repeater {
            model: ["Белые", "Чёрные"]
            delegate: LabelText {
                required property string modelData
                text: modelData
                font.pixelSize: 12
                font.weight: Font.Medium
                color: Style.secondary
                leftPadding: 9
                Layout.preferredWidth: 120
                Layout.fillWidth: true
            }
        }
    }
    ListView {
        id: moves
        objectName: "moves"
        anchors.fill: parent
        anchors.topMargin: heading.height
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        model: table.rows.length
        ScrollBar.vertical: ScrollBar { width: 7 }
        delegate: Rectangle {
            id: row
            required property int index
            readonly property var modelData: table.rows[index] || {}
            width: ListView.view.width
            height: 35
            color: index % 2 ? "#f5f8fa" : "white"
            RowLayout {
                anchors.fill: parent
                anchors.leftMargin: 8
                anchors.rightMargin: 11
                anchors.topMargin: 1
                anchors.bottomMargin: 1
                spacing: 3
                LabelText {
                    text: row.modelData.number + "."
                    color: Style.secondary
                    font.pixelSize: 12
                    horizontalAlignment: Text.AlignHCenter
                    Layout.preferredWidth: 38
                }
                HalfMove { dataPoint: row.modelData.w }
                HalfMove { dataPoint: row.modelData.b }
            }
        }
    }
}
