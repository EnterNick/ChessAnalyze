pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

RowLayout {
    id: strip
    required property string label
    required property string kind
    required property var items
    required property int current
    property bool last: false
    property bool clickable: false
    property bool atRoot: false
    signal rootClicked()
    signal chosen(int index, var move)
    readonly property bool engine: kind === "variation" || kind === "live" || kind === "reply"
    readonly property color ink: kind === "reply" ? "#a42c3e" : clickable ? Style.accent : engine ? Style.engine : Style.accent
    Layout.fillWidth: true
    implicitHeight: 36
    spacing: 5

    Item {
        Layout.preferredWidth: 17; Layout.fillHeight: true
        Rectangle { x: 4; width: 2; height: strip.last ? parent.height / 2 : parent.height + 2; color: Style.line }
        Rectangle {
            x: 4; width: 12; height: 2; anchors.verticalCenter: parent.verticalCenter
            color: strip.current >= 0 ? strip.ink : Style.line
        }
    }
    ActionButton {
        id: rootButton
        objectName: strip.kind === "reply" ? "reply" : strip.clickable ? "compare" : ""
        Layout.preferredWidth: strip.width >= 405 ? 95 : 81
        leftPadding: 5; rightPadding: 5
        visible: strip.clickable
        compact: true
        text: strip.label
        tip: strip.kind === "reply" ? "Ответ соперника после сыгранного хода" :
                                     "Сравнить с рекомендацией Stockfish до хода"
        Accessible.name: text + ". " + tip
        Accessible.checked: strip.atRoot
        foreground: strip.atRoot ? "white" : strip.ink
        background: Rectangle {
            radius: 7
            color: strip.atRoot ? strip.ink : rootButton.hovered ? Style.mist : "white"
            border.width: rootButton.visualFocus ? 2 : 1
            border.color: rootButton.visualFocus ? Style.focus : Style.line
        }
        onClicked: strip.rootClicked()
    }
    LabelText {
        visible: !strip.clickable
        Layout.preferredWidth: strip.width >= 405 ? 95 : 81
        font.pixelSize: strip.width >= 405 ? 13 : 12
        font.weight: Font.DemiBold
        text: strip.label
        color: strip.current >= 0 || strip.engine ? strip.ink : Style.secondary
    }
    ListView {
        id: list
        orientation: ListView.Horizontal
        Layout.fillWidth: true
        Layout.preferredHeight: 36
        clip: true
        model: strip.items
        spacing: 5
        currentIndex: strip.current
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.horizontal: ScrollBar { height: 4 }
        function reveal() {
            if (strip.current < 1) positionViewAtBeginning()
            else if (strip.current < count) positionViewAtIndex(strip.current, ListView.Contain)
        }
        onModelChanged: Qt.callLater(reveal)
        onCurrentIndexChanged: Qt.callLater(reveal)
        onWidthChanged: Qt.callLater(reveal)
        delegate: ActionButton {
            id: moveButton
            required property int index
            required property var modelData
            readonly property bool selected: strip.current === index
            objectName: strip.kind + "_" + (strip.engine ? index : modelData.id)
            compact: true
            focusPolicy: index === Math.max(0, strip.current) ? Qt.StrongFocus : Qt.ClickFocus
            topInset: 0; bottomInset: 0
            leftPadding: 8; rightPadding: 8
            foreground: selected ? "white" : Style.ink
            text: strip.engine ? modelData : (modelData.marked ? "★ " : "") + modelData.title
            tip: strip.label + " · " + text
            Accessible.name: tip
            Accessible.checked: selected
            onClicked: strip.chosen(index, modelData)
            background: Rectangle {
                radius: 7
                color: moveButton.selected ? strip.ink : moveButton.hovered ? "#dce9ef" : Style.mist
                border.width: moveButton.visualFocus ? 2 : 0
                border.color: Style.focus
            }
        }
    }
}
