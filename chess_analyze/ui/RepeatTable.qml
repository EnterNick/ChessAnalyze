pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Rectangle {
    id: table
    required property var lab
    readonly property var insight: lab.insights
    readonly property var view: insight.view
    readonly property bool dialogOpen: options.visible
    readonly property bool shortPanel: height < 400
    readonly property bool interrupted: !!view.scanError || view.scanCancelled
    readonly property var phases: ["Все стадии", "Дебют", "Миттельшпиль", "Эндшпиль"]
    readonly property bool filtered: !!view.phase || view.errors.length !== view.errorOptions.length || view.repeatOnly
    signal showExamples()
    signal filtersRequested()
    radius: 14
    color: Style.paper

    function quantity(n, forms) {
        const last = n % 10
        const many = (n % 100 >= 11 && n % 100 <= 14) || !last || last > 4
        return Style.count(n) + " " + forms[many ? 2 : last === 1 ? 0 : 1]
    }
    function choose(index) {
        const row = view.rows[index]
        if (row && view.key !== row.key) insight.select(row.key)
        rows.currentIndex = index
        rows.forceActiveFocus(Qt.TabFocusReason)
    }
    function syncSelection() {
        rows.currentIndex = view.rows.findIndex(row => row.key === view.key)
        if (rows.currentIndex >= 0) rows.positionViewAtIndex(rows.currentIndex, ListView.Contain)
    }
    onViewChanged: if (visible) Qt.callLater(syncSelection)
    onVisibleChanged: if (visible) Qt.callLater(syncSelection)

    component FilterBox: CheckBox {
        id: box
        indicator: Rectangle {
            x: box.leftPadding
            y: Math.round((box.height - height) / 2)
            implicitWidth: 18; implicitHeight: 18
            color: box.checked ? Style.accent : box.hovered ? Style.mist : Style.paper
            radius: 5
            border.width: box.visualFocus ? 2 : 1
            border.color: box.visualFocus ? Style.focus : box.checked ? Style.accent : "#96acbb"
            LabelText {
                anchors.centerIn: parent
                visible: box.checked
                text: "✓"; color: "white"; font.weight: Font.Bold
            }
        }
        spacing: 8
        HoverHandler { cursorShape: Qt.PointingHandCursor }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: table.shortPanel ? 9 : 14
        spacing: table.shortPanel ? 4 : 9
        RowLayout {
            Layout.fillWidth: true
            LabelText {
                Layout.fillWidth: true
                font.weight: Font.Bold
                font.pixelSize: table.shortPanel || table.width < 355 ? 14 : 15
                text: table.interrupted || table.view.scanning ? "Проверка вариантов" :
                      "В выборке  ·  " + table.quantity(table.view.repeatTotal, ["ход", "хода", "ходов"]) + "  /  " +
                      table.quantity(table.view.repeatGames, ["партия", "партии", "партий"])
                Accessible.name: "В выборке ходов " + table.view.repeatTotal + ", партий " + table.view.repeatGames
            }
            ActionButton {
                compact: true
                visible: table.filtered
                objectName: "resetRepeats"
                text: table.width >= 410 ? "Сбросить" : ""
                symbol: text ? "" : "close"
                tip: "Сбросить фильтры повторений"
                foreground: Style.accent
                onClicked: table.insight.resetRepeats()
            }
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: 6
            Choice {
                objectName: "repeatPhase"
                Layout.fillWidth: true
                implicitWidth: 130
                implicitHeight: 32
                model: table.phases
                currentIndex: Math.max(0, table.phases.indexOf(table.view.phase))
                Accessible.name: "Стадия партии. " + currentText
                onActivated: i => table.insight.setPhase(i ? table.phases[i] : "")
            }
            ActionButton {
                objectName: "repeatErrors"
                compact: true
                tone: "outline"
                text: table.view.errors.length === table.view.errorOptions.length ? "Все ошибки" :
                      "Категории · " + table.view.errors.length
                tip: "Выбрать категории ошибок"
                onClicked: options.open()
            }
        }
        FilterBox {
            objectName: "repeatOnly"
            text: "Хотя бы в двух партиях"
            font.family: Style.family
            font.pixelSize: 13
            palette.text: Style.ink
            palette.highlight: Style.accent
            checked: table.view.repeatOnly
            padding: 1
            onToggled: table.insight.setRepeatOnly(checked)
        }
        RowLayout {
            Layout.fillWidth: true
            Layout.leftMargin: 9
            Layout.rightMargin: 15
            visible: table.view.rows.length > 0
            LabelText {
                text: "Событие"
                color: Style.secondary; font.pixelSize: 12
                Layout.fillWidth: true
            }
            LabelText { text: "Ходы"; color: Style.secondary; font.pixelSize: 12 }
            LabelText {
                text: "Партии"
                Layout.preferredWidth: 54
                horizontalAlignment: Text.AlignRight
                color: Style.secondary; font.pixelSize: 12
            }
        }
        ListView {
            id: rows
            objectName: "repeatTable"
            Layout.fillHeight: true; Layout.fillWidth: true
            visible: count > 0
            model: table.view.tab === "repeats" ? table.view.rows : []
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            activeFocusOnTab: true
            highlightMoveDuration: 0
            Keys.onDownPressed: table.choose(Math.min(count - 1, currentIndex + 1))
            Keys.onUpPressed: table.choose(Math.max(0, currentIndex - 1))
            Keys.onReturnPressed: table.showExamples()
            Keys.onEnterPressed: table.showExamples()
            Keys.onSpacePressed: table.showExamples()
            ScrollBar.vertical: ScrollBar {}
            delegate: ItemDelegate {
                id: row
                required property int index
                required property var modelData
                readonly property bool chosen: table.view.key === modelData.key
                objectName: "repeat_" + modelData.key
                width: rows.width - 6
                height: Math.max(36, Math.min(47, Math.floor(rows.height / Math.max(1, rows.count))))
                focusPolicy: Qt.NoFocus
                leftPadding: 9
                rightPadding: 9
                topPadding: 0
                bottomPadding: 3
                onClicked: table.choose(index)
                Accessible.name: modelData.title + ", ходов " + modelData.total + ", партий " + modelData.games
                Accessible.checked: chosen
                HoverHandler { cursorShape: Qt.PointingHandCursor }
                background: Rectangle {
                    radius: 7
                    color: row.chosen ? Style.hint : row.hovered ? Style.mist : Style.paper
                    border.color: row.chosen && rows.activeFocus ? Style.focus : "transparent"
                    border.width: 2
                    Rectangle {
                        x: 9; y: parent.height - 8
                        width: Math.max(3, (parent.width - 124) * row.modelData.games / table.view.scale)
                        height: 3; radius: 1.5
                        color: row.chosen ? Style.accent : "#9abac1"
                        visible: row.modelData.key !== "unknown"
                    }
                }
                contentItem: RowLayout {
                    LabelText {
                        Layout.fillWidth: true
                        text: row.modelData.title
                        font.pixelSize: 13; font.weight: Font.DemiBold
                    }
                    LabelText { text: Style.count(row.modelData.total); font.pixelSize: 13 }
                    LabelText {
                        text: Style.count(row.modelData.games)
                        Layout.preferredWidth: 54
                        horizontalAlignment: Text.AlignRight
                        font.weight: Font.Bold; font.pixelSize: 13; color: Style.accent
                    }
                }
            }
        }
        ColumnLayout {
            visible: !rows.count
            Layout.fillHeight: true; Layout.fillWidth: true
            spacing: 6
            Item { Layout.fillHeight: true }
            LabelText {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                horizontalAlignment: Text.AlignHCenter
                font.pixelSize: 13
                text: table.view.scanning ? "Проверено партий  " + table.insight.scanProgress + " из " + table.view.scanTotal :
                      table.view.scanError || (table.view.scanCancelled ? "Проверка остановлена" :
                      table.view.repeatOnly && table.view.repeatTotal ? "Нет повторов в разных партиях" :
                      "По этим фильтрам нет ошибок")
            }
            ProgressBar {
                visible: table.view.scanning
                Layout.fillWidth: true
                from: 0; to: Math.max(1, table.view.scanTotal)
                value: table.insight.scanProgress
                palette.highlight: Style.accent
            }
            ActionButton {
                objectName: "repeatAction"
                Layout.alignment: Qt.AlignHCenter
                compact: true
                tone: "accent"
                text: table.view.scanning ? "Отменить" : table.interrupted ? "Обновить" :
                      table.view.repeatOnly ? "Показать все события" : table.filtered ? "Сбросить" : "Изменить фильтры"
                onClicked: {
                    if (table.view.scanning) table.insight.cancelScan()
                    else if (table.interrupted) table.lab.refresh()
                    else if (table.view.repeatOnly) table.insight.setRepeatOnly(false)
                    else if (table.filtered) table.insight.resetRepeats()
                    else table.filtersRequested()
                }
            }
            Item { Layout.fillHeight: true }
        }
        LabelText {
            Layout.fillWidth: true
            visible: table.height > 520 && rows.count > 0
            text: "Полосы показывают число партий. В одной партии возможны разные события."
            font.pixelSize: 12; color: Style.secondary; wrapMode: Text.Wrap
        }
    }

    PanelPopup {
        id: options
        parent: Overlay.overlay
        preferredWidth: 360
        title: "Категории ошибок"
        Repeater {
            model: table.view.errorOptions.length
            delegate: FilterBox {
                required property int index
                readonly property var modelData: table.view.errorOptions[index]
                objectName: "error_" + modelData.key
                text: modelData.title
                checked: table.view.errors.includes(modelData.key)
                font.family: Style.family
                font.pixelSize: 14
                palette.highlight: Style.accent; palette.text: Style.ink
                onToggled: table.insight.toggleError(modelData.key)
            }
        }
        LabelText {
            Layout.fillWidth: true; wrapMode: Text.Wrap
            text: "Если снять последнюю отметку, снова будут выбраны все категории."
            font.pixelSize: 13; color: Style.secondary
        }
        ActionButton {
            objectName: "applyErrors"
            text: "Готово"; tone: "primary"
            Layout.alignment: Qt.AlignRight
            onClicked: options.close()
        }
    }
}
