pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

Popup {
    id: dialog
    required property var lab
    readonly property var detail: visible ? lab.detail : ({label:"", games:0, total:0, count:0, rows:[]})
    property bool grouped: false
    property bool returning: false
    property real savedY: 0
    width: Math.min(parent.width - 26, 780)
    height: Math.min(parent.height - 26, Math.max(256, 150 + list.contentHeight))
    anchors.centerIn: parent
    focus: true
    modal: true
    padding: 18
    background: Rectangle { radius: 15; color: Style.paper }
    Overlay.modal: Rectangle { color: "#510b2239" }
    function restore() {
        returning = true
        open()
    }
    onOpened: {
        if (returning) {
            returning = false
            list.forceLayout()
            list.currentIndex = lab.origin.index
            list.contentY = savedY
            list.positionViewAtIndex(list.currentIndex, ListView.Contain)
            list.forceActiveFocus()
        } else {
            grouped = false
            list.positionViewAtBeginning()
        }
    }
    contentItem: ColumnLayout {
        spacing: 10
        RowLayout {
            Layout.fillWidth: true
            LabelText {
                Layout.fillWidth: true
                font.pixelSize: 19; font.weight: Font.Bold
                text: dialog.detail.label
            }
            ActionButton {
                objectName: "closeSources"
                tip: "Закрыть список"; compact: true; symbol: "close"
                onClicked: dialog.close()
            }
        }
        RowLayout {
            Layout.fillWidth: true
            LabelText {
                Layout.fillWidth: true
                text: "Партий " + dialog.detail.games + "  ·  Позиций " + dialog.detail.total
                font.pixelSize: 13; color: Style.secondary
            }
            ActionButton {
                visible: dialog.detail.total !== dialog.detail.games
                tone: dialog.grouped ? "accent" : "outline"
                compact: true
                text: "По партиям"
                tip: "Оставить первую позицию каждой партии в списке"
                onClicked: {
                    dialog.grouped = !dialog.grouped
                    dialog.lab.group(dialog.grouped)
                    list.positionViewAtBeginning()
                }
            }
        }
        Rectangle { Layout.fillWidth: true; height: 1; color: Style.line }
        ListView {
            id: list
            objectName: "sourceList"
            activeFocusOnTab: true
            Keys.onReturnPressed: dialog.lab.openPosition(currentIndex)
            Layout.fillWidth: true; Layout.fillHeight: true
            model: dialog.detail.rows
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar {}
            spacing: 4
            delegate: ItemDelegate {
                id: entry
                required property int index
                required property var modelData
                objectName: "bookPosition_" + index
                width: list.width - 8
                height: 67
                leftPadding: 12; rightPadding: 10
                background: Rectangle {
                    color: entry.hovered || entry.visualFocus || entry.ListView.isCurrentItem ? Style.hint : entry.index % 2 ? "#f5f8fa" : "white"
                    radius: 9
                }
                onClicked: {
                    list.currentIndex = index
                    dialog.savedY = list.contentY
                    dialog.lab.openPosition(index)
                }
                contentItem: RowLayout {
                    spacing: 10
                    ColumnLayout {
                        Layout.fillWidth: true
                        spacing: 3
                        LabelText {
                            Layout.fillWidth: true
                            font.weight: Font.DemiBold
                            text: entry.modelData.error || entry.modelData.title
                        }
                        LabelText {
                            Layout.fillWidth: true
                            text: [entry.modelData.site, entry.modelData.date, entry.modelData.time, entry.modelData.color, entry.modelData.score]
                                .filter(x => x).join("  ·  ")
                            font.pixelSize: 12; color: Style.secondary
                        }
                    }
                    ColumnLayout {
                        Layout.preferredWidth: dialog.width > 600 ? 155 : 100
                        spacing: 3
                        LabelText { text: entry.modelData.move; color: Style.accent; font.weight: Font.Bold }
                        LabelText {
                            visible: !!text
                            text: entry.modelData.timeBefore ? "На часах " + entry.modelData.timeBefore : ""
                            font.pixelSize: 12; color: Style.secondary
                        }
                    }
                    ColumnLayout {
                        Layout.preferredWidth: dialog.width > 600 ? 142 : 84
                        spacing: 3
                        LabelText {
                            Layout.fillWidth: true; horizontalAlignment: Text.AlignRight
                            text: entry.modelData.mate || (entry.modelData.loss != null ?
                                Style.number(entry.modelData.loss) + " п.п." : entry.modelData.value || "—")
                            font.weight: Font.DemiBold
                            color: entry.modelData.loss > 0 ? Style.warn : Style.ink
                            font.pixelSize: 13
                        }
                        LabelText {
                            Layout.fillWidth: true; horizontalAlignment: Text.AlignRight
                            text: entry.modelData.expected != null ? "E  " + Style.number(entry.modelData.expected) + "%" : ""
                            font.pixelSize: 12; color: Style.secondary
                        }
                    }
                    Image { visible: dialog.width >= 550; source: Style.image("next"); sourceSize: Qt.size(14,14) }
                }
            }
            footer: ActionButton {
                visible: list.count < dialog.detail.count
                height: visible ? 40 : 0
                text: "Показать ещё"
                tone: "accent"
                onClicked: {
                    const y = list.contentY
                    dialog.lab.more()
                    list.contentY = y
                }
            }
        }
    }
}
