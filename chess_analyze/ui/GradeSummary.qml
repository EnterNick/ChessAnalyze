pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts

PanelPopup {
    id: sheet
    required property var desk
    signal selected()
    objectName: "summaryPopup"
    title: "Итоги партии"
    preferredWidth: 508

    readonly property var rows: desk.timeline.totals
    readonly property bool complete: !!desk.reports.active?.complete
    function count(side) {
        return rows.reduce((total, row) => total + row[side].length, 0)
    }

    ColumnLayout {
        Layout.fillWidth: true
        spacing: 4
        LabelText {
            Layout.fillWidth: true
            text: sheet.desk.game.w + " — " + sheet.desk.game.b + "    " + sheet.desk.game.score
            font.pixelSize: 15; font.weight: Font.DemiBold
        }
        LabelText {
            Layout.fillWidth: true
            color: sheet.complete ? Style.secondary : Style.warn
            text: (sheet.complete ? "" : "Промежуточный итог · ") + (sheet.desk.reports.active?.label || "")
            font.pixelSize: 12; wrapMode: Text.Wrap
        }
        LabelText {
            Layout.fillWidth: true
            visible: sheet.desk.gradingV2
            text: "Оценка 1.10 · предварительные и спорные ходы показаны отдельно."
            color: Style.secondary; font.pixelSize: 12; wrapMode: Text.Wrap
        }
    }

    component Count: ActionButton {
        required property var row
        required property string side
        readonly property int n: row[side].length
        objectName: "gradeCount_" + row.key + "_" + side
        text: n ? Style.count(n) : "—"
        tip: row.title + " · " + (side === "w" ? "белые" : "чёрные")
        Accessible.name: tip + " · " + text
        enabled: n > 0
        tone: n ? "accent" : "ghost"
        compact: true
        Layout.preferredWidth: 76
        Layout.preferredHeight: 30
        onClicked: {
            sheet.close()
            sheet.desk.selectCategory(row.key, side)
            sheet.selected()
        }
    }

    ColumnLayout {
        Layout.fillWidth: true
        spacing: 4
        RowLayout {
            Layout.fillWidth: true
            spacing: 10
            LabelText { text: "Категория"; Layout.fillWidth: true; color: Style.secondary }
            LabelText { text: "Белые"; Layout.preferredWidth: 76; horizontalAlignment: Text.AlignHCenter }
            LabelText { text: "Чёрные"; Layout.preferredWidth: 76; horizontalAlignment: Text.AlignHCenter }
        }
        Repeater {
            model: sheet.rows
            delegate: RowLayout {
                id: record
                required property var modelData
                Layout.fillWidth: true
                spacing: 10
                GradeBadge { grade: record.modelData }
                LabelText {
                    text: record.modelData.title
                    wrapMode: Text.Wrap
                    Layout.fillWidth: true
                    color: record.modelData.rated ? Style.ink : Style.secondary
                }
                Count { row: record.modelData; side: "w" }
                Count { row: record.modelData; side: "b" }
            }
        }
        Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Style.line; Layout.topMargin: 5 }
        RowLayout {
            Layout.fillWidth: true
            spacing: 10
            LabelText { text: "Всего ходов"; Layout.fillWidth: true; font.weight: Font.Bold }
            Repeater {
                model: ["w", "b"]
                delegate: LabelText {
                    required property string modelData
                    text: Style.count(sheet.count(modelData)); font.weight: Font.Bold
                    Layout.preferredWidth: 76
                    horizontalAlignment: Text.AlignHCenter
                }
            }
        }
    }
    LabelText {
        Layout.fillWidth: true
        wrapMode: Text.Wrap
        color: Style.secondary
        font.pixelSize: 13
        text: "Нажмите на число и листайте выбранные ходы стрелками ← и →. Для возврата ко всем ходам выберите ход в записи партии."
    }
}
