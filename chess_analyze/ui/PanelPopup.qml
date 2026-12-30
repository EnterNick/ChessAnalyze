pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

Popup {
    id: popup
    property int preferredWidth: 530
    property string title
    property bool canClose: true
    default property alias body: column.data
    width: Math.min(preferredWidth, parent.width - 26)
    height: Math.min(parent.height - 26, column.implicitHeight + 40)
    anchors.centerIn: parent
    padding: 20
    focus: true
    modal: true
    closePolicy: canClose ? Popup.CloseOnEscape | Popup.CloseOnPressOutside : Popup.NoAutoClose
    background: Rectangle { radius: 16; color: Style.paper }
    Overlay.modal: Rectangle { color: "#510b2239" }
    onOpened: scroll.contentY = 0
    contentItem: Flickable {
        id: scroll
        contentWidth: width
        contentHeight: column.implicitHeight
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar { width: 5 }
        ColumnLayout {
            id: column
            width: parent.width - 4
            spacing: 13
            RowLayout {
                Layout.fillWidth: true
                LabelText {
                    text: popup.title
                    font.pixelSize: 20; font.weight: Font.Bold
                    Layout.fillWidth: true
                }
                ActionButton {
                    compact: true; symbol: "close"
                    visible: popup.canClose
                    tip: "Закрыть"
                    onClicked: popup.close()
                }
            }
        }
    }
}
