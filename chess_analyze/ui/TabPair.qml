pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic

Rectangle {
    id: pair
    property string firstLabel
    property string secondLabel
    property bool second: false
    property bool allowSecond: true
    signal selected(bool isSecond)
    implicitHeight: 38
    color: "#eaf0f4"
    radius: 10
    Row {
        anchors.fill: parent
        anchors.margins: 3
        Repeater {
            model: 2
            delegate: Button {
                id: tab
                required property int index
                property bool active: pair.second === (index === 1)
                width: (pair.width - 6) / 2
                height: pair.height - 6
                text: index === 1 ? pair.secondLabel : pair.firstLabel
                enabled: pair.enabled && (index === 0 || pair.allowSecond)
                Accessible.name: text
                Accessible.checked: active
                onClicked: pair.selected(index === 1)
                contentItem: LabelText {
                    text: tab.text
                    horizontalAlignment: Text.AlignHCenter
                    font.pixelSize: 13
                    font.weight: tab.active ? Font.DemiBold : Font.Medium
                    color: !tab.enabled ? "#8b99a5" : tab.active ? Style.accent : Style.secondary
                }
                background: Rectangle {
                    radius: 8
                    color: tab.active ? "white" : tab.hovered ? "#dfebf1" : "transparent"
                    border.width: tab.visualFocus ? 2 : tab.active ? 1 : 0
                    border.color: tab.visualFocus ? Style.focus : "#dbe4ea"
                }
                HoverHandler { cursorShape: tab.enabled ? Qt.PointingHandCursor : Qt.ArrowCursor }
            }
        }
    }
}
