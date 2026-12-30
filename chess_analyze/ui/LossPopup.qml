pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Popup {
    id: sheet
    required property var desk
    signal selected()
    property string side: ""
    readonly property var probe: desk.probe.state
    readonly property int baseline: desk.reports.active?.budget.nodes || 0
    readonly property int deeper: [300000,1000000,3000000,10000000].find(n => n > baseline) || 10000000
    readonly property var rows: desk.timeline.losses.filter(item => !side || item.side === side)

    objectName: "lossPopup"
    width: Math.min(460, parent.width - 30)
    height: Math.min(parent.height - 30, 240 + Math.max(2, Math.min(9, rows.length)) * 46)
    anchors.centerIn: parent
    padding: 20
    modal: true
    focus: true
    onAboutToShow: {
        side = desk.game.side
        list.positionViewAtBeginning()
    }
    background: Rectangle { radius: 15; color: Style.paper }
    Overlay.modal: Rectangle { color: "#510b2239" }
    contentItem: ColumnLayout {
        spacing: 10
        RowLayout {
            Layout.fillWidth: true
            LabelText {
                Layout.fillWidth: true
                text: "Потери за ход"
                font.weight: Font.Bold
                font.pixelSize: 20
            }
            ActionButton {
                symbol: "close"; compact: true
                tip: "Закрыть"
                onClicked: sheet.close()
            }
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: 6
            Repeater {
                model: ["", "w", "b"]
                delegate: ActionButton {
                    required property int index
                    required property string modelData
                    objectName: "lossSide_" + index
                    text: ["Все", "Белые", "Чёрные"][index]
                    tone: sheet.side === modelData ? "accent" : "outline"
                    compact: true
                    Layout.fillWidth: true
                    Accessible.checked: sheet.side === modelData
                    onClicked: {
                        sheet.side = modelData
                        list.positionViewAtBeginning()
                    }
                }
            }
        }
        LabelText {
            text: "По убыванию потери ожидаемого результата, в п.п."
            font.pixelSize: 12
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            color: Style.secondary
        }
        RowLayout {
            Layout.fillWidth: true
            visible: sheet.rows.length > 0 && !!sheet.desk.runner.state.path
            ActionButton {
                objectName: "checkLosses"
                compact: true
                tone: sheet.probe.busy ? "alert" : "accent"
                text: sheet.probe.busy ? "Стоп" : "Проверить " + Math.min(3,sheet.rows.length)
                symbol: sheet.probe.busy ? "stop" : "focus"
                tip: "Дополнительный поиск до ходов с наибольшими потерями. Основной отчёт сохраняется."
                onClicked: sheet.probe.busy ? sheet.desk.probe.stop() : sheet.desk.checkLosses(sheet.side,sheet.deeper)
            }
            LabelText {
                Layout.fillWidth: true
                color: sheet.probe.error ? Style.warn : Style.secondary
                font.pixelSize: 12; wrapMode: Text.Wrap
                text: sheet.probe.error || (sheet.probe.batch ?
                      "Проверено " + sheet.probe.completed + " из " + sheet.probe.batch + " · " +
                      Style.count(sheet.probe.nodes) + " узл." :
                      "MultiPV · " + Style.count(sheet.deeper) + " узл. на позицию")
            }
        }
        ListView {
            id: list
            objectName: "rankedLosses"
            Layout.fillHeight: true
            Layout.fillWidth: true
            boundsBehavior: Flickable.StopAtBounds
            clip: true
            model: sheet.rows
            ScrollBar.vertical: ScrollBar { width: 6 }
            LabelText {
                anchors.centerIn: parent
                visible: !list.count
                color: Style.secondary
                text: "На рассчитанных ходах потерь нет"
            }
            delegate: ItemDelegate {
                id: row
                required property var modelData
                required property int index
                objectName: "rank_" + index
                readonly property string score: sheet.probe.checked[String(modelData.ply)] || ""
                width: list.width - 8
                height: 46
                padding: 10
                Accessible.name: modelData.title + ", " + Style.number(modelData.value) + " п.п."
                onClicked: {
                    const checkedPosition = !!row.score
                    sheet.desk.select(modelData.ply)
                    if (checkedPosition) sheet.desk.startStudy(true)
                    else sheet.desk.compare(0)
                    sheet.selected()
                    sheet.close()
                }
                background: Rectangle {
                    radius: 8
                    color: row.hovered || row.visualFocus ? Style.hint : row.index % 2 ? Style.mist : Style.paper
                }
                contentItem: RowLayout {
                    spacing: 10
                    Rectangle {
                        implicitWidth: 13; implicitHeight: 13; radius: 7
                        color: row.modelData.side === "w" ? "white" : Style.ink
                        border.width: row.modelData.side === "w" ? 1 : 0
                        border.color: Style.secondary
                    }
                    LabelText {
                        text: row.modelData.title
                        font.weight: Font.DemiBold
                        Layout.fillWidth: true
                    }
                    LabelText {
                        text: row.score
                        visible: !!text
                        color: Style.accent; font.weight: Font.Bold; font.pixelSize: 13
                    }
                    Rectangle {
                        Layout.preferredWidth: Math.min(152, list.width * (row.score ? 0.26 : 0.4))
                        height: 6; radius: 3
                        color: Style.line
                        Rectangle {
                            width: parent.width * row.modelData.value / 100
                            height: 6; radius: 3
                            color: "#ca6731"
                        }
                    }
                    LabelText {
                        text: Style.number(row.modelData.value)
                        Layout.preferredWidth: 58
                        horizontalAlignment: Text.AlignRight
                        font.weight: Font.DemiBold
                        color: Style.warn
                    }
                }
                HoverHandler { cursorShape: Qt.PointingHandCursor }
            }
        }
    }
}
