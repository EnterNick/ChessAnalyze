pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic

ComboBox {
    id: control
    implicitHeight: 36
    font.family: Style.family
    font.pixelSize: 13
    leftPadding: 11
    rightPadding: 25
    hoverEnabled: true
    wheelEnabled: false
    Accessible.name: displayText
    indicator: Image {
        source: Style.image("down")
        width: 15
        height: 15
        x: control.width - width - 8
        anchors.verticalCenter: parent.verticalCenter
        opacity: control.enabled ? 0.9 : 0.4
    }
    contentItem: LabelText {
        text: control.displayText
        font: control.font
        color: control.enabled ? Style.ink : Style.secondary
    }
    background: Rectangle {
        color: control.hovered && control.enabled ? "#f3f8fa" : "white"
        radius: 8
        border.color: control.visualFocus ? Style.accent : "#d1dce5"
        border.width: control.visualFocus ? 2 : 1
    }
    delegate: ItemDelegate {
        id: item
        required property int index
        width: ListView.view.width
        height: 36
        highlighted: control.highlightedIndex === index
        contentItem: LabelText {
            font.pixelSize: 13
            color: item.index === control.currentIndex ? Style.accent : Style.ink
            text: control.textAt(item.index)
        }
        background: Rectangle {
            radius: 6
            color: item.highlighted ? Style.hint : "transparent"
        }
    }
    popup: Popup {
        y: control.height + 3
        width: control.width
        implicitHeight: Math.min(contentItem.implicitHeight + 10, 290)
        margins: 8
        padding: 5
        contentItem: ListView {
            clip: true
            implicitHeight: contentHeight
            model: control.popup.visible ? control.delegateModel : null
            currentIndex: control.highlightedIndex
            highlightRangeMode: ListView.ApplyRange
            ScrollBar.vertical: ScrollBar {}
        }
        background: Rectangle { color: "white"; border.color: "#bdccd8"; radius: 9 }
    }
}
