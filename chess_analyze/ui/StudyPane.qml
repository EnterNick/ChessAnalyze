pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Rectangle {
    id: pane
    required property var desk
    signal configure()
    signal showBoard()
    readonly property var pos: desk.position
    readonly property var probe: desk.probe.state
    readonly property bool dialogOpen: options.visible
    readonly property string fen: pos.fen
    property bool previous: false
    readonly property var rows: previous ? probe.previous : probe.lines
    readonly property var sizes: [10000,30000,100000,300000,1000000,3000000,10000000]
    onFenChanged: previous = false
    implicitHeight: 225
    radius: 14
    color: Style.paper

    ColumnLayout {
        anchors.fill: parent; anchors.margins: 11
        spacing: 6
        RowLayout {
            Layout.fillWidth: true
            spacing: 5
            LabelText {
                Layout.fillWidth: true
                font.weight: Font.Bold; font.pixelSize: 15
                text: pane.probe.name || "Stockfish"
            }
            LabelText {
                text: pane.probe.busy ? "Поиск…" : pane.probe.cached ? "Из кэша" :
                      pane.probe.depth ? "Гл. " + pane.probe.depth : "MultiPV"
                color: Style.secondary; font.pixelSize: 12
            }
            ActionButton {
                objectName: "probeAuto"; compact: true; text: "Авто"
                tone: pane.probe.auto ? "accent" : "outline"
                tip: "Пересчитывать при каждом ходе"
                Accessible.checked: pane.probe.auto
                onClicked: pane.desk.probe.automatic(!pane.probe.auto)
            }
            ActionButton {
                objectName: "probeStart"; compact: true
                symbol: pane.probe.busy ? "stop" : "refresh"
                tone: pane.probe.busy ? "alert" : "outline"
                tip: pane.probe.busy ? "Остановить поиск" : "Пересчитать позицию"
                onClicked: pane.probe.busy ? pane.desk.probe.stop() : pane.desk.probe.refresh()
            }
            ActionButton {
                objectName: "probeSettings"; compact: true
                symbol: "tune"; tone: "outline"
                tip: "Лимит и сохранённые результаты · " + Style.count(pane.probe.nodes) + " узлов"
                onClicked: options.open()
            }
        }
        TabPair {
            objectName: "probeTabs"; Layout.fillWidth: true
            firstLabel: pane.pos.shown === "Начало" ? "Начальная позиция" : "После " + pane.pos.shown + "  ·  поиск"
            secondLabel: pane.probe.hasPrevious ? "Вместо " + pane.pos.shown : "Вместо хода"
            allowSecond: pane.probe.hasPrevious
            second: pane.previous
            onSelected: second => pane.previous = second
        }
        LabelText {
            Layout.fillWidth: true
            font.pixelSize: 12; color: pane.probe.error ? Style.warn : Style.secondary
            text: pane.probe.error || (Style.count(pane.probe.nodes) + " узл.  ·  За белых  ·  " +
                (pane.rows.length ? "Нажмите для просмотра" : pane.probe.busy ? "Идёт расчёт" :
                  pane.probe.score && !pane.previous ? "Конец партии" : "Запустите поиск"))
        }
        ListView {
            id: lines
            objectName: "probeRows"
            Layout.fillWidth: true; Layout.fillHeight: true
            clip: true; spacing: 5; model: pane.rows
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar { width: 5 }
            delegate: ItemDelegate {
                id: suggestion
                required property var modelData
                required property int index
                width: lines.width - 6; height: 49
                onActiveFocusChanged: if (activeFocus) lines.positionViewAtIndex(index, ListView.Contain)
                objectName: "candidate_" + index
                hoverEnabled: true
                padding: 6
                Accessible.name: "Просмотреть " + modelData.title + ", за белых " + modelData.score
                onClicked: {
                    pane.desk.previewLine(modelData.pv, pane.previous)
                    pane.showBoard()
                }
                background: Rectangle {
                    color: suggestion.hovered ? "#dce9ef" : suggestion.modelData.chosen ? Style.hint :
                           suggestion.modelData.played ? Style.peach : Style.mist
                    border.width: suggestion.visualFocus ? 2 : 0
                    border.color: Style.focus; radius: 8
                }
                contentItem: ColumnLayout {
                    spacing: 0
                    RowLayout {
                        Layout.fillWidth: true
                        LabelText {
                            text: suggestion.modelData.score
                            color: Style.accent; font.weight: Font.Bold
                        }
                        LabelText {
                            Layout.fillWidth: true
                            color: Style.secondary; font.pixelSize: 12
                            text: [suggestion.modelData.rank ? "№ " + suggestion.modelData.rank : "Отд. поиск",
                                   suggestion.modelData.played ? "Партия" : "", suggestion.modelData.chosen ? "Выбран" : ""]
                                .filter(x => x).join(" · ")
                        }
                        LabelText { text: "Просмотр ›"; color: Style.engine; font.pixelSize: 12 }
                    }
                    LabelText { text: suggestion.modelData.title; Layout.fillWidth: true; font.pixelSize: 13 }
                }
                ToolTip.visible: hovered
                ToolTip.delay: 450
                ToolTip.text: modelData.title + " · Глубина " + modelData.depth + " · " + Style.count(modelData.nodes) + " узл."
                HoverHandler { cursorShape: Qt.PointingHandCursor }
            }
        }
    }
    PanelPopup {
        id: options
        title: "Поиск по позиции"
        LabelText {
            Layout.fillWidth: true; wrapMode: Text.Wrap
            text: "Лимит для проверки вариантов. Отчёт партии и статистика останутся без изменений."
        }
        Choice {
            objectName: "probeLimit"
            Layout.fillWidth: true
            model: pane.sizes.map(n => Style.count(n) + " узлов")
            currentIndex: pane.sizes.indexOf(pane.probe.nodes)
            onActivated: i => { pane.desk.probe.limit(pane.sizes[i]); options.close() }
        }
        LabelText { visible: pane.probe.profiles.length > 0; text: "Сохранённые результаты" }
        Choice {
            objectName: "savedProbes"
            visible: count > 0
            Layout.fillWidth: true
            textRole: "label"
            model: pane.probe.profiles
            currentIndex: model.findIndex(row => row.key === pane.probe.key)
            displayText: currentIndex < 0 ? "Открыть сохранённый поиск" : currentText
            onActivated: i => { pane.desk.probe.recall(i); options.close() }
        }
        ActionButton {
            text: "Настроить движок"; tone: "outline"
            onClicked: { options.close(); pane.configure() }
        }
    }
}
