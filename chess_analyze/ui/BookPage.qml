pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Flickable {
    id: view
    required property var lab
    signal currentPosition()
    readonly property var book: lab.explorer
    readonly property var info: book.state
    readonly property bool promoting: board.promoting
    readonly property bool stacked: width < 910
    readonly property int side: Math.floor(stacked ? Math.min(width - 10, Math.max(300, height - 90), 530) :
        Math.max(302,Math.min(width * 0.43, height - 108, width - 537)))
    readonly property int rightWidth: stacked ? width - 10 : width - side - 26
    contentWidth: width
    contentHeight: Math.max(branches.y + branches.height, leftColumn.height) + 10
    clip: true
    boundsBehavior: Flickable.StopAtBounds
    ScrollBar.vertical: ScrollBar {}
    function move(uci) {
        view.book.follow(uci)
        if (stacked) contentY = 0
    }

    Column {
        id: leftColumn
        x: view.stacked ? (view.width - width) / 2 : 0
        width: view.side
        spacing: 10
        RowLayout {
            width: parent.width
            spacing: 6
            ActionButton {
                objectName: "bookHome"
                compact: true; tone: "outline"; symbol: "first"
                tip: "К начальной позиции"
                onClicked: view.book.reset()
            }
            ActionButton {
                objectName: "bookBack"
                compact: true; tone: "outline"; symbol: "prev"
                tip: "Вернуться на ход"
                enabled: view.info.history.length > 0
                onClicked: view.book.backTo(view.info.history.length - 1)
            }
            ListView {
                id: path
                Layout.fillWidth: true
                Layout.preferredHeight: 34
                orientation: ListView.Horizontal
                model: view.info.history
                clip: true
                onModelChanged: Qt.callLater(path.positionViewAtEnd)
                ScrollBar.horizontal: ScrollBar { height: 5 }
                delegate: ActionButton {
                    required property var modelData
                    compact: true
                    text: modelData.title
                    leftPadding: 5; rightPadding: 5
                    tone: path.count === modelData.ply ? "accent" : "ghost"
                    onClicked: view.book.backTo(modelData.ply)
                }
                LabelText {
                    visible: !path.count; anchors.centerIn: parent
                    text: view.info.custom ? "Из партии" : "Начало"
                    color: Style.secondary; font.pixelSize: 13
                }
            }
            ActionButton {
                objectName: "bookFlip"
                compact: true; tone: "outline"; symbol: "flip"
                tip: "Перевернуть доску"
                onClicked: view.book.flip()
            }
        }
        Board {
            id: board
            objectName: "bookBoard"
            width: view.side; height: width
            desk: view.book
            marking: false
        }
        RowLayout {
            width: parent.width
            ActionButton {
                objectName: "bookPosition"
                Layout.fillWidth: true
                compact: view.side < 435
                symbol: view.side < 380 ? "" : "focus"
                text: view.side < 380 ? "Из разбора" : "Позиция из разбора"
                tip: "Перейти к позиции, открытой на вкладке разбора"
                tone: "outline"
                onClicked: view.currentPosition()
            }
            ActionButton {
                objectName: "bookStudy"
                Layout.fillWidth: true
                compact: view.side < 435
                symbol: view.side < 380 ? "" : "compare"
                text: "Свой вариант"
                tip: "Открыть позицию из первой подходящей партии с её историей ходов"
                enabled: view.info.visits > 0
                tone: "primary"
                onClicked: view.book.study()
            }
        }
    }

    ColumnLayout {
        id: branches
        x: view.stacked ? 0 : view.side + 17
        y: view.stacked ? leftColumn.height + 16 : 0
        width: view.rightWidth
        height: view.stacked ? 710 : Math.max(555,view.height - 4)
        spacing: 12
        Rectangle {
            Layout.fillWidth: true
            implicitHeight: summary.implicitHeight + 28
            color: Style.paper; radius: 14
            ColumnLayout {
                id: summary
                anchors.centerIn: parent; width: parent.width - 30
                spacing: 10
                LabelText {
                    text: view.info.name
                    Layout.fillWidth: true; wrapMode: Text.Wrap
                    maximumLineCount: 2; font.pixelSize: 18; font.weight: Font.Bold
                }
                RowLayout {
                    Layout.fillWidth: true
                    Rectangle {
                        width: 15; height: 15; radius: 8
                        color: view.book.position.turn === "w" ? "white" : Style.ink
                        border.color: "#70849a"
                    }
                    LabelText {
                        Layout.fillWidth: true
                        text: "Ход " + (view.book.position.turn === "w" ? "белых" : "чёрных")
                        font.pixelSize: 13; font.weight: Font.Medium
                    }
                    Choice {
                        id: role
                        objectName: "bookRole"
                        implicitWidth: 140; implicitHeight: 32
                        Layout.preferredWidth: view.rightWidth < 480 ? 133 : 169
                        readonly property var keys: ["","own","opponent"]
                        model: ["Все ходы","Мои ходы","Ходы соперников"]
                        currentIndex: keys.indexOf(view.info.role)
                        onActivated: i => view.book.setRole(keys[i])
                    }
                    ActionButton {
                        objectName: "bookGames"
                        compact: true; tone: "accent"
                        enabled: view.info.visits > 0
                        text: "Партий  " + view.info.visits
                        tip: "Открыть партии с этой позицией"
                        onClicked: view.book.details("position")
                    }
                }
                LabelText {
                    Layout.fillWidth: true; font.pixelSize: 12; color: Style.secondary
                    wrapMode: Text.Wrap
                    text: "Ход игрока в " + view.info.own + " из " + view.info.visits + " партий.  " +
                          "В " + view.info.wins + "    Н " + view.info.draws + "    П " + view.info.defeats +
                          (view.info.ended ? "    Без продолжения " + view.info.ended : "") +
                          (!view.info.history.length && !view.info.custom && !view.info.role && view.info.nonstandard ?
                            "\nПартий с другой начальной позицией — " + view.info.nonstandard : "")
                }
            }
        }

        Rectangle {
            id: table
            Layout.fillWidth: true; Layout.fillHeight: true
            Layout.minimumHeight: 216
            color: Style.paper; radius: 14
            readonly property bool compact: width < 550
            readonly property int sanWidth: compact ? 48 : 65
            readonly property int wdlWidth: compact ? 78 : Math.min(210, width * 0.25)
            readonly property int metricWidth: compact ? 52 : 69
            component Head: LabelText {
                font.pixelSize: 11; color: Style.secondary
                horizontalAlignment: Text.AlignHCenter
                Layout.preferredWidth: table.metricWidth
            }
            ColumnLayout {
                anchors.fill: parent; anchors.margins: table.compact ? 11 : 15
                spacing: 7
                LabelText {
                    Layout.fillWidth: true
                    text: "Продолжения  ·  " + view.info.count
                    font.pixelSize: 16; font.weight: Font.Bold
                }
                RowLayout {
                    Layout.fillWidth: true; Layout.rightMargin: 7
                    spacing: 6
                    LabelText { text: "Ход"; font.pixelSize: 11; color: Style.secondary; Layout.preferredWidth: table.sanWidth }
                    LabelText { text: "Частота"; font.pixelSize: 11; color: Style.secondary; Layout.fillWidth: true }
                    Head { text: "В  /  Н  /  П"; Layout.preferredWidth: table.wdlWidth }
                    Head { text: "Оценка" }
                    Head { text: "Потеря" }
                    Item { Layout.preferredWidth: 32 }
                }
                ListView {
                    id: lines
                    objectName: "bookLines"
                    Layout.fillWidth: true; Layout.fillHeight: true
                    clip: true; spacing: 5
                    boundsBehavior: Flickable.StopAtBounds
                    model: view.info.rows
                    onModelChanged: positionViewAtBeginning()
                    ScrollBar.vertical: ScrollBar {}
                    LabelText {
                        visible: !lines.count
                        anchors.centerIn: parent
                        width: parent.width - 12
                        horizontalAlignment: Text.AlignHCenter
                        wrapMode: Text.Wrap; color: Style.secondary
                        text: view.lab.status.busy ? "Строим дерево…" :
                              view.info.visits ? "В этой позиции партии закончились." :
                                "В выборке нет этой позиции. Вернитесь на ход или измените фильтры."
                    }
                    delegate: Rectangle {
                        id: row
                        required property int index
                        required property var modelData
                        readonly property var info: modelData
                        width: lines.width - 7
                        height: 60
                        color: pick.hovered || pick.visualFocus ? Style.hint : index % 2 ? "white" : "#f4f7fa"
                        radius: 9
                        ItemDelegate {
                            id: pick
                            objectName: "bookMove_" + row.info.uci
                            anchors.fill: parent
                            anchors.rightMargin: 36
                            background: Item {}
                            Accessible.name: row.info.san + "  " + row.info.count + " партий"
                            HoverHandler { cursorShape: Qt.PointingHandCursor }
                            onClicked: view.move(row.info.uci)
                            ToolTip.visible: hovered
                            ToolTip.delay: 500
                            ToolTip.text: "Моих ходов " + row.info.own + " из " + row.info.count +
                                "  ·  Оценено " + row.info.evaluated + "  ·  Матовых " + row.info.mates
                        }
                        RowLayout {
                            anchors.fill: parent
                            spacing: 6
                            LabelText {
                                Layout.preferredWidth: table.sanWidth
                                font.weight: Font.Bold; font.pixelSize: 15; color: Style.accent
                                leftPadding: 4
                                text: row.info.san
                            }
                            ColumnLayout {
                                Layout.fillWidth: true; spacing: 5
                                LabelText {
                                    Layout.fillWidth: true
                                    text: Style.percent(row.info.frequency) + "  ·  " + row.info.count
                                    font.pixelSize: table.compact ? 11 : 13
                                    font.weight: Font.DemiBold
                                }
                                Rectangle {
                                    Layout.fillWidth: true
                                    height: 5; radius: 3; color: Style.line
                                    Rectangle {
                                        height: 5; radius: 3; color: "#298d84"
                                        width: parent.width * row.info.frequency / 100
                                    }
                                }
                            }
                            ColumnLayout {
                                Layout.preferredWidth: table.wdlWidth; Layout.fillWidth: false; spacing: 5
                                LabelText {
                                    Layout.fillWidth: true; font.pixelSize: table.compact ? 11 : 13
                                    horizontalAlignment: Text.AlignHCenter
                                    text: [row.info.wins,row.info.draws,row.info.defeats].join(" / ")
                                }
                                Row {
                                    id: outcomeBar
                                    Layout.fillWidth: true
                                    height: 5
                                    Repeater {
                                        model: [row.info.wins,row.info.draws,row.info.defeats]
                                        delegate: Rectangle {
                                            required property int index
                                            required property int modelData
                                            width: outcomeBar.width * modelData / row.info.count
                                            height: 5; radius: 2
                                            color: [Style.accent,"#94a9bc","#ce7043"][index]
                                        }
                                    }
                                }
                            }
                            Repeater {
                                model: 2
                                delegate: ColumnLayout {
                                    id: number
                                    required property int index
                                    Layout.preferredWidth: table.metricWidth
                                    Layout.fillWidth: false
                                    spacing: 1
                                    LabelText {
                                        Layout.fillWidth: true; horizontalAlignment: Text.AlignHCenter
                                        font.weight: Font.DemiBold; font.pixelSize: 13
                                        color: number.index && row.info.over ? Style.warn : Style.ink
                                        text: number.index ? Style.number(row.info.loss) :
                                              row.info.cp == null && row.info.mates ? "#" :
                                              (row.info.cp > 0 ? "+" : "") + Style.number(row.info.cp)
                                    }
                                    LabelText {
                                        Layout.fillWidth: true; horizontalAlignment: Text.AlignHCenter
                                        font.pixelSize: 11; color: Style.secondary
                                        text: "n " + (number.index ? row.info.lossCount : row.info.cpCount)
                                    }
                                }
                            }
                            ActionButton {
                                objectName: "bookSource_" + row.info.uci
                                symbol: "archive"; compact: true
                                tip: "Партии после " + row.info.san
                                onClicked: view.book.details(row.info.uci)
                            }
                        }
                    }
                }
                LabelText {
                    Layout.fillWidth: true
                    color: Style.secondary; font.pixelSize: 12; wrapMode: Text.Wrap
                    text: "В / Н / П — результаты игрока. Медианы показывают оценку за белых после хода и потерю игрока в п.п. Число примеров указано под оценкой."
                }
            }
        }
        Rectangle {
            Layout.fillWidth: true
            visible: view.info.problems.length > 0
            implicitHeight: 110; radius: 13; color: Style.paper
            ColumnLayout {
                anchors.fill: parent; anchors.margins: 12; spacing: 6
                RowLayout {
                    Layout.fillWidth: true
                    LabelText {
                        text: "Повторные потери > " + view.lab.filters.threshold + " п.п."
                        font.weight: Font.Bold; font.pixelSize: 14; Layout.fillWidth: true
                    }
                    ActionButton {
                        compact: true; symbol: "prev"; tip: "Предыдущая позиция"
                        enabled: problems.currentIndex > 0; onClicked: problems.decrementCurrentIndex()
                    }
                    LabelText { text: (problems.currentIndex + 1) + " / " + problems.count; font.pixelSize: 12 }
                    ActionButton {
                        compact: true; symbol: "next"; tip: "Следующая позиция"
                        enabled: problems.currentIndex < problems.count - 1; onClicked: problems.incrementCurrentIndex()
                    }
                }
                ListView {
                    id: problems
                    Layout.fillWidth: true; Layout.fillHeight: true
                    orientation: ListView.Horizontal
                    clip: true
                    model: view.info.problems
                    snapMode: ListView.SnapOneItem
                    highlightRangeMode: ListView.StrictlyEnforceRange
                    delegate: RowLayout {
                        id: issue
                        required property var modelData
                        width: problems.width; height: problems.height
                        ActionButton {
                            text: issue.modelData.title
                            tone: "alert"; compact: true
                            onClicked: view.book.issue(issue.modelData.index)
                        }
                        ColumnLayout {
                            Layout.fillWidth: true; spacing: 2
                            LabelText { Layout.fillWidth: true; text: issue.modelData.name || "Позиция"; font.pixelSize: 12 }
                            LabelText {
                                text: "Медиана " + Style.number(issue.modelData.median) + " п.п."
                                font.pixelSize: 12; color: Style.secondary
                            }
                        }
                        ActionButton {
                            compact: true; text: "Партий  " + issue.modelData.count; symbol: "archive"
                            onClicked: view.book.details(issue.modelData.key)
                        }
                    }
                }
            }
        }
    }
}
