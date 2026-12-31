pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts

ColumnLayout {
    id: pane
    required property var desk
    signal enterMoves()
    readonly property bool dialogOpen: live.dialogOpen
    property alias confirmingCut: comparison.confirming
    required property bool stacked
    signal configure()
    signal browseLosses()
    signal showGrade()
    signal showTotals()
    signal showBoard()
    readonly property var engineState: desk.runner.state
    readonly property var pos: desk.position
    readonly property var report: desk.reports.active
    readonly property bool inGame: !!engineState.gameId && engineState.gameId === desk.game.id
    required property bool dense
    readonly property real minimum: (pos.study ? 356 : engineHeader.implicitHeight + 192) + comparison.implicitHeight + 28
    readonly property bool exact: !!report && report.complete && report.key === engineState.key
    readonly property bool full: exact && engineState.budget.nodes >= 10000000
    spacing: dense ? 9 : 13

    Rectangle {
        id: engineHeader
        visible: !pane.pos.study
        Layout.fillWidth: true
        implicitHeight: summary.implicitHeight + (pane.dense ? 20 : 26)
        radius: 14
        color: Style.paper
        ColumnLayout {
            id: summary
            anchors.centerIn: parent
            width: parent.width - 30
            spacing: pane.dense ? 6 : 10
            RowLayout {
                Layout.fillWidth: true
                spacing: 6
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 1
                    LabelText {
                        Layout.fillWidth: true
                        text: pane.engineState.busy ? (pane.engineState.testing ? "Проверка движка" :
                            pane.engineState.checking ? "Проверка ходов" :
                            pane.inGame ? "Идёт разбор" : "Разбор другой партии") :
                            pane.report?.name || pane.engineState.name || "Stockfish"
                        font.pixelSize: pane.dense ? 16 : 17
                        font.weight: Font.Bold
                    }
                    LabelText {
                        Layout.fillWidth: true
                        font.pixelSize: 12
                        color: Style.secondary
                        text: {
                            if (pane.engineState.testing) return "UCI"
                            if (pane.engineState.checking) return pane.inGame ?
                                "Ход " + Math.min(pane.engineState.checkCount + 1, pane.engineState.checkTotal) +
                                " из " + pane.engineState.checkTotal : "Проверяется другая партия"
                            if (pane.engineState.busy) return pane.engineState.count + " из " + pane.engineState.total + " позиций"
                            if (pane.report) {
                                const budget = pane.report.budget
                                return Style.count(budget.nodes) + " узл. " +
                                    (pane.report.complete ? " ·  Сохранено" : " ·  " + pane.report.saved + " поз.")
                            }
                            if (!pane.engineState.path) return "Укажите путь к движку"
                            return Style.count(pane.engineState.budget.nodes) + " узлов на позицию"
                        }
                    }
                }
                ActionButton {
                    symbol: "tune"
                    tip: "Настроить поиск"
                    objectName: "engineConfig"
                    enabled: !pane.engineState.busy
                    compact: true
                    onClicked: pane.configure()
                }
                ActionButton {
                    id: primary
                    objectName: "analyse"
                    tone: pane.engineState.busy ? "alert" : pane.exact ? "accent" : "primary"
                    symbol: pane.engineState.busy ? "stop" : ""
                    text: {
                        if (pane.engineState.busy) return pane.engineState.stopping ? "Остановка" : "Стоп"
                        if (!pane.engineState.path) return "Выбрать"
                        if (pane.exact) return pane.full ? "Лимиты" : "Углубить"
                        if (pane.report && !pane.report.complete && pane.report.key === pane.engineState.key)
                            return "Продолжить"
                        return "Разобрать"
                    }
                    tip: pane.full ? "Изменить параметры" :
                        pane.exact ? "Создать отдельный отчёт с большим лимитом узлов" : ""
                    enabled: !pane.engineState.stopping
                    onClicked: {
                        if (pane.engineState.busy) pane.desk.runner.stop()
                        else if (!pane.engineState.path || pane.full) pane.configure()
                        else if (pane.exact) pane.desk.deeper()
                        else pane.desk.analyse()
                    }
                }
            }
            Rectangle {
                visible: pane.engineState.busy && !pane.engineState.testing
                Layout.fillWidth: true
                height: 5
                radius: 3
                color: Style.line
                Rectangle {
                    width: parent.width * (pane.engineState.checking ?
                        pane.engineState.checkCount / Math.max(1, pane.engineState.checkTotal) :
                        pane.engineState.count / Math.max(1, pane.engineState.total))
                    height: parent.height
                    color: Style.accent
                    radius: 3
                }
            }
            Choice {
                visible: count > 1
                Layout.fillWidth: true
                implicitHeight: 32
                objectName: "reports"
                model: pane.desk.reports.items
                textRole: "label"
                currentIndex: pane.desk.reports.index
                onActivated: index => pane.desk.chooseReport(index)
            }
        }
    }

    Rectangle {
        radius: 14
        color: Style.paper
        Layout.fillWidth: true
        Layout.fillHeight: true
        Layout.minimumHeight: pane.pos.study ? 136 : 181
        Layout.maximumHeight: pane.pos.study ? 172 : 1500
        ColumnLayout {
            anchors.fill: parent
            anchors.topMargin: 8
            anchors.bottomMargin: pane.stacked ? 10 : 7
            spacing: 0
            RowLayout {
                Layout.fillWidth: true
                Layout.leftMargin: 16
                Layout.rightMargin: 10
                LabelText {
                    text: pane.desk.categories && pane.report ? "Ходы" : "Ходы партии"
                    font.pixelSize: 17
                    font.weight: Font.Bold
                }
                LabelText {
                    Layout.fillWidth: true
                    text: pane.pos.ply + " / " + pane.desk.game.length
                    font.pixelSize: 12
                    color: Style.secondary
                }
                ActionButton {
                    objectName: "showTotals"
                    visible: pane.desk.categories && !!pane.report && !pane.pos.study
                    text: "Итоги"
                    compact: true; tone: "outline"
                    tip: "Категории ходов белых и чёрных"
                    onClicked: pane.showTotals()
                }
                ActionButton {
                    objectName: "largest"
                    visible: !!(pane.desk.game.side === "w" ? pane.desk.timeline.whiteMax :
                                pane.desk.game.side === "b" ? pane.desk.timeline.blackMax :
                                pane.desk.timeline.maximum)
                    tip: pane.desk.game.side ? "Наибольшая потеря игрока " + pane.desk.game.owner :
                                               "Наибольшая потеря обеих сторон"
                    tone: "accent"
                    symbol: pane.width >= 425 ? "focus" : ""
                    compact: true
                    text: "Макс. потеря"
                    onClicked: {
                        pane.desk.largest(pane.desk.game.side)
                        pane.showBoard()
                    }
                }
                ActionButton {
                    objectName: "lossMenu"
                    visible: !!pane.desk.timeline.maximum
                    symbol: "down"
                    compact: true
                    tone: "outline"
                    tip: "Все потери по убыванию"
                    onClicked: pane.browseLosses()
                }
            }
            RowLayout {
                readonly property var selection: pane.pos.subset
                visible: !!selection.count
                Layout.fillWidth: true
                Layout.leftMargin: 16
                Layout.rightMargin: 10
                LabelText {
                    objectName: "categorySelection"
                    Layout.fillWidth: true
                    color: Style.accent; font.pixelSize: 13; font.weight: Font.DemiBold
                    text: parent.visible ? parent.selection.name + " · " +
                          (parent.selection.side === "w" ? "белые" : "чёрные") + " · " +
                          (parent.selection.index + 1) + " из " + parent.selection.count : ""
                }
                ActionButton {
                    objectName: "clearCategory"
                    compact: true; text: "Все ходы"; symbol: "close"
                    onClicked: pane.desk.selectCategory("", "")
                }
            }
            MoveList { desk: pane.desk; Layout.fillWidth: true; Layout.fillHeight: true }
        }
    }

    Comparison {
        id: comparison
        Layout.fillWidth: true
        desk: pane.desk
        dense: pane.dense
        onEnterMoves: pane.enterMoves()
        onShowGrade: pane.showGrade()
        onShowBoard: pane.showBoard()
    }
    StudyPane {
        id: live
        visible: pane.pos.study
        Layout.minimumHeight: 202
        Layout.fillHeight: true
        Layout.fillWidth: true
        desk: pane.desk
        onConfigure: pane.configure()
        onShowBoard: pane.showBoard()
    }
}
