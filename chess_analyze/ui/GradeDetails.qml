pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts

PanelPopup {
    id: sheet
    required property var desk
    readonly property var pos: desk.position
    readonly property var grade: pos.grade
    readonly property var report: desk.reports.active
    property var comparison: null
    property string related: ""
    onAboutToShow: related = desk.lab.relatedTitle()
    readonly property bool comparing: !!comparison
    readonly property bool compact: width < 540
    title: comparing ? "Сравнение · " + pos.played : "Как получена оценка"
    preferredWidth: comparing ? 680 : 506
    onClosed: comparison = null
    readonly property Flickable scroll: contentItem as Flickable
    onComparingChanged: if (scroll) scroll.contentY = 0

    function compareWith(id) {
        comparison = desk.compareReports(id)
    }
    Shortcut {
        sequence: "PgDown"; enabled: sheet.visible && !profiles.popup.visible
        onActivated: sheet.scroll.contentY = Math.max(0, Math.min(sheet.scroll.contentHeight - sheet.scroll.height,
                                                                  sheet.scroll.contentY + sheet.scroll.height - 30))
    }
    Shortcut {
        sequence: "PgUp"; enabled: sheet.visible && !profiles.popup.visible
        onActivated: sheet.scroll.contentY = Math.max(0, sheet.scroll.contentY - sheet.scroll.height + 30)
    }
    Connections {
        target: sheet.desk
        enabled: sheet.visible && sheet.comparing
        function onReportsChanged() { sheet.compareWith(sheet.comparison?.selected || 0) }
    }

    RowLayout {
        visible: !sheet.comparing
        Layout.fillWidth: true
        spacing: 9
        GradeBadge { grade: sheet.grade; size: 26 }
        LabelText {
            text: sheet.pos.played + " · " + (sheet.grade.title || "")
            font.pixelSize: 18; font.weight: Font.Bold
            color: sheet.grade.color || Style.ink
            wrapMode: Text.Wrap
            Layout.fillWidth: true
        }
    }
    LabelText {
        visible: !sheet.comparing
        text: Style.prose(sheet.grade.text)
        Layout.fillWidth: true
        wrapMode: Text.Wrap
        font.pixelSize: 15
    }
    LabelText {
        objectName: "gradeReason"
        visible: !sheet.comparing && sheet.grade.reason !== sheet.grade.text
        text: Style.prose(sheet.grade.reason)
        Layout.fillWidth: true
        wrapMode: Text.Wrap
    }
    CheckDetails {
        visible: sheet.desk.gradingV2 && !sheet.comparing
        Layout.fillWidth: true
        desk: sheet.desk
        onAnalyseRequested: { sheet.close(); sheet.desk.analyse() }
    }

    RowLayout {
        visible: !sheet.comparing
        Layout.fillWidth: true
        spacing: 8
        ActionButton {
            objectName: "showGradeFact"
            visible: !!sheet.grade.factLine
            text: sheet.grade.factLine === "best" ? "Показать «Вместо»" : "Показать ответ"
            tip: "Перейти к позиции из пояснения на доске"
            compact: true; tone: "accent"; symbol: "focus"
            onClicked: { sheet.close(); sheet.desk.showFact() }
        }
        ActionButton {
            id: compareButton
            objectName: "compareReports"
            text: "Сравнить отчёты"
            compact: true; tone: "outline"; symbol: "compare"
            onClicked: {
                sheet.compareWith(0)
                backButton.forceActiveFocus(Qt.TabFocusReason)
            }
        }
    }
    Rectangle {
        visible: !sheet.comparing
        Layout.fillWidth: true
        implicitHeight: facts.implicitHeight + 20
        color: Style.mist; radius: 9
        ColumnLayout {
            id: facts
            width: parent.width - 22
            anchors.centerIn: parent
            spacing: 5
            Repeater {
                model: [[["confirmed", "neutral"].includes(sheet.grade.status) ? "Отчёт за белых" : "За белых",
                         (sheet.pos.before || "—") + " → " + (sheet.pos.after || "—")],
                        ["Вместо " + sheet.pos.played, sheet.grade.alternative || ""],
                        ["Ответ соперника", sheet.grade.reply || ""],
                        ["В партии дальше", sheet.pos.actualNext || ""]]
                delegate: RowLayout {
                    required property var modelData
                    Layout.fillWidth: true
                    visible: !!modelData[1]
                    LabelText { Layout.fillWidth: true; text: parent.modelData[0]; color: Style.secondary }
                    LabelText { font.weight: Font.DemiBold; text: parent.modelData[1] }
                }
            }
        }
    }
    LabelText {
        Layout.fillWidth: true
        visible: !sheet.comparing && !!sheet.grade.opening
        wrapMode: Text.Wrap
        text: "Известная позиция после хода · " + (sheet.grade.opening || "")
        font.pixelSize: 13; color: Style.accent
    }
    LabelText {
        visible: !sheet.comparing
        Layout.fillWidth: true; wrapMode: Text.Wrap
        color: Style.secondary; font.pixelSize: 13
        text: sheet.desk.gradingV2 ?
              "Ничья даёт половину очка. Шкала позиции сглаживает оценки в пешках. Для зевка нужны потеря свыше 20 п.п. и снижение по шкале позиции минимум на 10 пунктов." :
              "Ожидаемый результат учитывает половину очка за ничью. Он отражает оценку движка. Другая глубина поиска может изменить рекомендацию и категорию."
    }
    LabelText {
        visible: !sheet.comparing
        Layout.fillWidth: true; wrapMode: Text.Wrap
        color: Style.secondary; font.pixelSize: 12
        text: sheet.report?.label || ""
    }

    RowLayout {
        visible: sheet.comparing
        Layout.fillWidth: true
        spacing: 8
        ActionButton {
            id: backButton
            objectName: "backToGrade"
            compact: true; tone: "outline"; symbol: "back"
            text: "К оценке"
            onClicked: {
                sheet.comparison = null
                compareButton.forceActiveFocus(Qt.TabFocusReason)
            }
        }
        Item { Layout.fillWidth: true; visible: !profiles.visible }
        Choice {
            id: profiles
            objectName: "otherReport"
            Layout.fillWidth: true
            Layout.minimumWidth: 80
            textRole: "label"
            model: sheet.comparison?.items || []
            visible: count > 0
            currentIndex: model.findIndex(item => item.id === sheet.comparison?.selected)
            displayText: currentIndex < 0 ? "Другой отчёт" : currentText
            Accessible.name: "Второй отчёт · " + displayText
            onActivated: i => sheet.compareWith(model[i].id)
        }
        ActionButton {
            objectName: "refreshComparison"
            compact: true; symbol: "refresh"; tip: "Проверить отчёты заново"
            onClicked: sheet.compareWith(sheet.comparison?.selected || 0)
        }
    }
    LabelText {
        objectName: "comparisonError"
        visible: !!sheet.comparison?.error
        Layout.fillWidth: true
        text: sheet.comparison?.error || ""
        wrapMode: Text.Wrap
    }
    component ReportTable: ColumnLayout {
        id: table
        property bool settings: false
        visible: !!sheet.comparison?.rows
        Layout.fillWidth: true
        spacing: 0
        Repeater {
            model: (table.settings ? sheet.comparison?.settings : sheet.comparison?.rows) || []
            delegate: Rectangle {
                id: metric
                required property int index
                required property var modelData
                readonly property int rowIndex: (table.settings ? (sheet.comparison?.rows?.length || 0) : 0) + index
                Layout.fillWidth: true
                implicitHeight: cells.implicitHeight + (sheet.compact ? 6 : 8)
                color: rowIndex === 0 ? Style.hint : rowIndex % 2 ? Style.paper : Style.mist
                radius: 5
                RowLayout {
                    id: cells
                    width: parent.width - (sheet.compact ? 8 : 20)
                    anchors.centerIn: parent
                    spacing: 4
                    Repeater {
                        model: metric.modelData
                        delegate: LabelText {
                            required property int index
                            required property string modelData
                            objectName: "reportCell_" + metric.rowIndex + "_" + index
                            Layout.fillWidth: true
                            Layout.preferredWidth: 1
                            horizontalAlignment: index ? Text.AlignHCenter : Text.AlignLeft
                            wrapMode: Text.Wrap
                            text: Style.prose(modelData)
                            color: metric.rowIndex === 0 ? Style.accent : index ? Style.ink : Style.secondary
                            font.pixelSize: sheet.compact ? 12 : 14
                            font.weight: index && metric.rowIndex <= 1 ? Font.Bold : Font.Normal
                        }
                    }
                }
            }
        }
    }
    ReportTable {}
    Repeater {
        model: sheet.comparison?.rows ? [["Ответ", sheet.comparison.reply],
                                         ["Вместо", sheet.comparison.instead]] : []
        delegate: RowLayout {
            id: line
            required property var modelData
            Layout.fillWidth: true
            spacing: 12
            LabelText {
                Layout.alignment: Qt.AlignTop
                Layout.preferredWidth: 62
                text: line.modelData[0]
                font.weight: Font.DemiBold
                color: Style.accent
            }
            LabelText {
                Layout.fillWidth: true
                text: Style.prose(line.modelData[1])
                wrapMode: Text.Wrap
            }
        }
    }
    ReportTable { settings: true }
    LabelText {
        objectName: "searchDifferences"
        visible: !!sheet.comparison?.conditions
        Layout.fillWidth: true
        text: sheet.comparison?.conditions || ""
        wrapMode: Text.Wrap
        font.pixelSize: 13; color: Style.secondary
    }
    LabelText {
        visible: !!sheet.comparison?.notice
        Layout.fillWidth: true
        text: sheet.comparison?.notice || ""
        wrapMode: Text.Wrap
        font.pixelSize: 13; color: Style.secondary
    }
    ActionButton {
        objectName: "relatedMoves"
        visible: !sheet.comparing && !!sheet.related
        text: "Ещё такие ходы  ·  " + sheet.related
        compact: true; tone: "accent"
        onClicked: { sheet.close(); sheet.desk.lab.showRelated() }
    }
    LabelText {
        Layout.fillWidth: true
        visible: !sheet.comparing && !sheet.desk.game.demo && !sheet.desk.game.side &&
                 !sheet.related && sheet.desk.game.platform === "local" && !sheet.desk.lab.filters.player
        text: "Чтобы увидеть повторения, выберите игрока в статистике или укажите свой цвет в архиве."
        font.pixelSize: 13; color: Style.secondary; wrapMode: Text.Wrap
    }
    RowLayout {
        Layout.fillWidth: true
        ActionButton {
            objectName: "gradeDeeper"
            visible: !!sheet.report?.complete && !!sheet.desk.runner.state.path &&
                     sheet.report?.budget.nodes < 10000000 && !sheet.desk.runner.state.busy
            text: "Углубить разбор"
            tip: "Создать отчёт с большим лимитом узлов для всей партии"
            tone: "outline"
            onClicked: { sheet.close(); sheet.desk.deeper() }
        }
        Item { Layout.fillWidth: true }
        ActionButton {
            objectName: "closeGradeReason"
            text: "К доске"; tone: "primary"
            onClicked: sheet.close()
        }
    }
}
