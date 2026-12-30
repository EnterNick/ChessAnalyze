pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts

GridLayout {
    id: totals
    required property var stats
    columns: 3
    columnSpacing: 8
    Repeater {
        model: ["Новые", "Уже есть", "Пропущено"]
        delegate: Rectangle {
            id: stat
            required property int index
            required property string modelData
            Layout.fillWidth: true
            Layout.preferredWidth: 120
            implicitHeight: 75
            color: index === 0 ? Style.hint : index === 2 && totals.stats.skipped ? Style.peach : Style.mist
            radius: 10
            Column {
                anchors.centerIn: parent
                width: parent.width - 12
                spacing: 1
                LabelText {
                    text: [totals.stats.fresh,totals.stats.duplicates,totals.stats.skipped][stat.index] || 0
                    font.pixelSize: 20; font.weight: Font.Bold
                    anchors.horizontalCenter: parent.horizontalCenter
                    color: stat.index === 0 ? Style.accent : Style.ink
                }
                LabelText {
                    text: stat.modelData
                    font.pixelSize: 12
                    color: Style.secondary
                    anchors.horizontalCenter: parent.horizontalCenter
                }
            }
        }
    }
}
