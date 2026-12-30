pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Rectangle {
    id: tabs
    required property string site
    signal selected(string key)
    implicitHeight: 38
    radius: 10
    color: "#eaf0f4"
    RowLayout {
        anchors.fill: parent
        anchors.margins: 3
        spacing: 0
        Repeater {
            model: [{key:"chess",label:"Chess.com"}, {key:"lichess",label:"Lichess"},
                    {key:"local",label:tabs.width > 250 ? "На устройстве" : "Локально"}]
            delegate: Button {
                id: tab
                required property var modelData
                objectName: "site_" + modelData.key
                readonly property bool chosen: modelData.key === tabs.site
                Layout.preferredWidth: implicitContentWidth + 7
                Layout.fillWidth: true
                Layout.fillHeight: true
                text: modelData.label
                Accessible.name: text
                Accessible.checked: chosen
                hoverEnabled: true
                padding: 1
                onClicked: tabs.selected(modelData.key)
                contentItem: LabelText {
                    text: tab.text
                    horizontalAlignment: Text.AlignHCenter
                    font.pixelSize: tabs.width > 286 ? 13 : 12
                    font.weight: tab.chosen ? Font.DemiBold : Font.Medium
                    color: tab.chosen ? Style.accent : Style.secondary
                }
                background: Rectangle {
                    radius: 8
                    color: tab.chosen ? "white" : tab.hovered ? "#dfebf1" : "transparent"
                    border.width: tab.visualFocus ? 2 : tab.chosen ? 1 : 0
                    border.color: tab.visualFocus ? Style.focus : "#dbe4ea"
                }
                HoverHandler { cursorShape: Qt.PointingHandCursor }
            }
        }
    }
}
