pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts

Rectangle {
    id: bar
    required property var lab
    readonly property var origin: lab.origin
    signal back(int page)
    color: "#e5eef3"
    height: visible ? 44 : 0
    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: bar.width < 630 ? 12 : 20
        anchors.rightMargin: anchors.leftMargin
        spacing: 6
        ActionButton {
            objectName: "backToOrigin"
            compact: true
            symbol: "back"
            tone: "outline"
            text: bar.origin.page === 2 ? "К примерам" : bar.origin.kind === "positions" ? "К списку" :
                  bar.origin.page === 3 ? "К дебютам" : "К архиву"
            tip: "Вернуться к исходному списку · Alt+←"
            onClicked: bar.back(bar.origin.page)
        }
        LabelText {
            Layout.fillWidth: true
            visible: bar.width > 660
            leftPadding: 8
            text: bar.origin.title
            color: Style.secondary; font.pixelSize: 13
        }
        Item { Layout.fillWidth: true; visible: bar.width <= 660 }
        ActionButton {
            visible: bar.origin.count > 0
            objectName: "previousExample"
            symbol: "prev"; compact: true; tone: "outline"
            enabled: bar.origin.previous
            tip: "Предыдущий пример · Alt+↑"
            onClicked: bar.lab.adjacent(-1)
        }
        LabelText {
            visible: bar.origin.count > 0
            text: (bar.width < 590 ? "" : "Пример  ") + (bar.origin.index + 1) + " из " + bar.origin.count
            font.pixelSize: 13; font.weight: Font.DemiBold
            horizontalAlignment: Text.AlignHCenter
        }
        ActionButton {
            visible: bar.origin.count > 0
            objectName: "nextExample"
            symbol: "next"; compact: true; tone: "outline"
            enabled: bar.origin.next
            tip: "Следующий пример · Alt+↓"
            onClicked: bar.lab.adjacent(1)
        }
    }
}
