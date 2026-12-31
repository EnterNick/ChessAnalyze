pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts

ColumnLayout {
    id: panel
    required property var desk
    signal analyseRequested()
    readonly property var grade: desk.position.grade
    readonly property var report: desk.reports.active
    readonly property var runner: desk.runner.state
    readonly property bool checking: runner.checking && runner.checkReport === report?.id &&
                                     runner.checkPly === desk.position.ply
    readonly property bool hasChecks: (grade.readings?.length || 0) > 1
    readonly property bool provisional: grade.status === "provisional"
    readonly property bool disputed: grade.status === "disputed"
    readonly property bool confirmed: grade.status === "confirmed"
    readonly property bool incompatible: !!runner.path && !!runner.engineKey && !!report?.engineKey &&
                                         runner.engineKey !== report.engineKey
    readonly property int compatible: incompatible ? desk.reports.items.findIndex(
        item => item.complete && item.engineKey === runner.engineKey) : -1
    property string problem: ""
    property bool waiting: false
    onVisibleChanged: { problem = ""; waiting = false }
    spacing: 9

    Connections {
        target: panel.desk.runner
        function onNotice(message, error) {
            if (panel.waiting) {
                panel.problem = error ? message : ""
                panel.waiting = false
            }
        }
    }

    Rectangle {
        Layout.fillWidth: true
        visible: panel.provisional || panel.confirmed || panel.disputed
        implicitHeight: statusText.implicitHeight + 18
        radius: 8
        color: panel.confirmed ? Style.hint : Style.peach
        LabelText {
            id: statusText
            objectName: "checkStatus"
            anchors.centerIn: parent
            width: parent.width - 22
            wrapMode: Text.Wrap
            font.pixelSize: 13; font.weight: Font.DemiBold
            color: panel.confirmed ? Style.accent : Style.ink
            text: panel.confirmed ? "Подтверждено · два последних расчёта согласны." :
                  panel.disputed ? (panel.grade.canCheck ?
                      "Можно сравнить варианты ещё раз с большим лимитом." :
                      "Обе проверки завершены. Категория остаётся спорной.") :
                  "Предварительно · ход пока исключён из статистики качества."
        }
    }

    RowLayout {
        Layout.fillWidth: true
        visible: (!!panel.grade.checkNodes && !panel.incompatible) || panel.checking
        spacing: 12
        ActionButton {
            objectName: "verifyMove"
            text: panel.checking ? "Остановить" : panel.disputed ? "Проверить глубже" : "Проверить ход"
            tone: panel.checking ? "alert" : (panel.provisional || panel.disputed ||
                  panel.grade.key === "check") ? "primary" : "outline"
            enabled: panel.checking ? !panel.runner.stopping : !panel.runner.busy && !!panel.runner.path
            tip: panel.checking ? "Остановить проверку хода" : "Сравнить лучший и сыгранный ходы из одной позиции"
            onClicked: {
                panel.problem = ""
                if (panel.checking) panel.desk.runner.stop()
                else {
                    panel.waiting = true
                    panel.desk.checkMove()
                }
            }
        }
        LabelText {
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            font.pixelSize: 12; color: Style.secondary
            text: !panel.runner.path ? "Укажите Stockfish в настройках." :
                  panel.checking ? "Stockfish сравнивает ходы из одной позиции…" :
                  panel.runner.busy ? "Дождитесь завершения разбора." :
                  "До трёх поисков по " + Style.count(panel.grade.checkNodes || 0) + " узлов из одной позиции."
        }
    }
    RowLayout {
        Layout.fillWidth: true
        visible: !!panel.grade.checkNodes && panel.incompatible && !panel.checking
        spacing: 12
        ActionButton {
            objectName: "compatibleReport"
            tone: "outline"
            enabled: !panel.runner.busy
            text: panel.compatible >= 0 ? "Открыть отчёт" : "Разобрать партию"
            onClicked: {
                if (panel.compatible >= 0) panel.desk.chooseReport(panel.compatible)
                else panel.analyseRequested()
            }
        }
        LabelText {
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            font.pixelSize: 12; color: Style.secondary
            text: "У этого отчёта другая сборка или сеть. Для проверки нужен отчёт текущего движка " +
                  "(" + panel.runner.name + ")."
        }
    }
    LabelText {
        Layout.fillWidth: true
        visible: !!panel.problem
        wrapMode: Text.Wrap
        text: panel.problem; color: Style.warn; font.pixelSize: 13
    }
    LabelText {
        Layout.fillWidth: true
        visible: panel.hasChecks
        text: "Продолжения · оценки за белых"
        font.weight: Font.DemiBold
    }
    Repeater {
        model: panel.grade.readings || []
        delegate: Rectangle {
            id: row
            required property int index
            required property var modelData
            objectName: "checkReading_" + index
            Layout.fillWidth: true
            implicitHeight: paths.implicitHeight + 18
            color: Style.mist; radius: 8
            ColumnLayout {
                id: paths
                width: parent.width - 22
                anchors.centerIn: parent
                spacing: 4
                RowLayout {
                    Layout.fillWidth: true
                    LabelText {
                        Layout.fillWidth: true
                        text: (row.index ? "Проверка " + row.index : "Отчёт") + " · " + row.modelData.title
                        wrapMode: Text.Wrap
                        font.weight: Font.DemiBold; font.pixelSize: 13
                    }
                    LabelText {
                        text: row.modelData.score
                        font.pixelSize: 13; font.weight: Font.DemiBold
                    }
                }
                LabelText {
                    Layout.fillWidth: true
                    text: Style.count(row.modelData.nodes || panel.report?.budget.nodes || 0) + " узлов" +
                          (row.modelData.drop == null ? "" : "  ·  Потеря " + Style.number(row.modelData.drop) + " п.п.") +
                          (row.modelData.smooth == null ? "" : "  ·  Позиция −" + Style.number(row.modelData.smooth) + " п.")
                    color: Style.secondary; wrapMode: Text.Wrap; font.pixelSize: 12
                }
                LabelText {
                    visible: row.modelData.reversed
                    Layout.fillWidth: true
                    text: "Сыгранный вариант оказался сильнее первого выбора движка."
                    color: Style.warn; wrapMode: Text.Wrap; font.pixelSize: 12
                }
                LabelText {
                    Layout.fillWidth: true
                    visible: row.modelData.best !== row.modelData.played
                    text: Style.prose((row.modelData.reversed ? "Выбор движка    " : "Лучший    ") + row.modelData.best)
                    color: Style.engine; wrapMode: Text.Wrap; font.pixelSize: 13
                }
                LabelText {
                    Layout.fillWidth: true
                    text: Style.prose("Сыграно    " + row.modelData.played)
                    wrapMode: Text.Wrap; font.pixelSize: 13
                }
            }
        }
    }
}
