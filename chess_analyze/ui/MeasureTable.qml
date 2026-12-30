pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

Column {
    id: table
    required property var view
    signal selected(string key)
    spacing: 7

    function caption(row) {
        if (!view.numeric) return String(row.total)
        if (!row.n) return "Нет данных"
        if (view.metric === "median") return "N = " + row.n + "   ·   " + Style.number(row.median) + " п.п."
        return row.above + " из " + row.n + "   ·   " + Style.percent(row.share)
    }

    Repeater {
        model: table.view.rows
        delegate: ItemDelegate {
            id: row
            required property var modelData
            readonly property bool chosen: modelData.key === table.view.key
            readonly property string title: modelData.key === "all" ? "Все ходы" : modelData.title
            objectName: "measure_" + modelData.key
            width: table.width
            height: table.width < 450 ? 52 : 56
            leftPadding: 13; rightPadding: 13; topPadding: 8; bottomPadding: 9
            Accessible.name: title + " · " + table.caption(modelData)
            Accessible.checked: chosen
            onClicked: table.selected(modelData.key)
            HoverHandler { cursorShape: Qt.PointingHandCursor }
            background: Rectangle {
                radius: 9
                color: row.chosen ? Style.hint : row.hovered ? "#f2f7f9" : Style.paper
                border.color: row.visualFocus ? Style.focus : row.chosen ? Style.accent : "#cddce6"
                border.width: row.visualFocus ? 2 : 1
            }
            contentItem: ColumnLayout {
                spacing: 6
                RowLayout {
                    Layout.fillWidth: true
                    LabelText {
                        Layout.fillWidth: true
                        text: row.title
                        font.pixelSize: table.width < 450 ? 13 : 14
                        font.weight: Font.DemiBold
                        color: row.chosen ? Style.accent : Style.ink
                    }
                    LabelText {
                        text: table.caption(row.modelData)
                        font.pixelSize: table.width < 450 ? 12 : 14
                        font.weight: Font.DemiBold
                    }
                }
                Rectangle {
                    Layout.fillWidth: true
                    implicitHeight: 6
                    radius: 3
                    color: row.chosen ? "#c4e3de" : "#e4edf3"
                    Rectangle {
                        width: parent.width * (row.modelData[table.view.field] || 0) / table.view.scale
                        height: parent.height
                        color: Style.accent
                        radius: 3
                    }
                }
            }
        }
    }
}
