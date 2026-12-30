pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

Choice {
    id: picker
    required property var accounts
    required property string selectedKey
    property string emptyLabel: "Все партии"
    signal picked(string key)
    textRole: "label"
    model: [{key:"",label:emptyLabel}].concat(accounts)
    currentIndex: Math.max(0, model.findIndex(row => row.key === selectedKey))
    onActivated: i => { if (model[i]) picked(model[i].key) }
    Accessible.name: "Игрок. " + currentText
    ToolTip.visible: hovered && !!currentText && !popup.visible
    ToolTip.text: currentText
    popup: Popup {
        id: menu
        y: picker.height + 3
        width: Math.max(248, picker.width)
        implicitHeight: Math.min(Math.max(38,list.contentHeight) + (search.visible ? 49 : 0) + 12, 294)
        margins: 8
        padding: 6
        focus: true
        onOpened: {
            search.clear()
            list.currentIndex = picker.currentIndex
            list.positionViewAtIndex(list.currentIndex, ListView.Contain)
            if (search.visible) search.forceActiveFocus()
            else list.forceActiveFocus()
        }
        function choose(index) {
            if (list.model[index]) picker.picked(list.model[index].key)
            close()
            picker.forceActiveFocus()
        }
        contentItem: ColumnLayout {
            spacing: 5
            Field {
                id: search
                objectName: picker.objectName + "_search"
                Layout.fillWidth: true
                visible: picker.count > 9
                placeholderText: "Поиск по нику"
                Accessible.name: placeholderText
                onTextChanged: list.currentIndex = 0
                onAccepted: menu.choose(list.currentIndex)
                Keys.onUpPressed: list.decrementCurrentIndex()
                Keys.onDownPressed: list.incrementCurrentIndex()
                Keys.onEscapePressed: menu.close()
            }
            ListView {
                id: list
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                readonly property string query: search.text.trim().toLowerCase()
                model: query ? picker.model.filter(r => r.label.toLowerCase().includes(query)) : picker.model
                highlightRangeMode: ListView.ApplyRange
                Keys.onReturnPressed: menu.choose(currentIndex)
                Keys.onEnterPressed: menu.choose(currentIndex)
                Keys.onEscapePressed: menu.close()
                ScrollBar.vertical: ScrollBar {}
                delegate: ItemDelegate {
                    id: row
                    required property int index
                    required property var modelData
                    width: ListView.view.width
                    height: 36
                    hoverEnabled: true
                    Accessible.name: modelData.label
                    onClicked: menu.choose(index)
                    contentItem: LabelText {
                        font.pixelSize: 13
                        color: row.modelData.key === picker.selectedKey ? Style.accent : Style.ink
                        text: row.modelData.label
                    }
                    background: Rectangle {
                        radius: 6
                        color: row.hovered || row.ListView.isCurrentItem ? Style.hint : "transparent"
                    }
                }
            }
            LabelText {
                visible: !list.count
                text: "Нет совпадений"
                Layout.leftMargin: 8
                font.pixelSize: 12
                color: Style.secondary
            }
        }
        background: Rectangle { color: "white"; border.color: "#bdccd8"; radius: 9 }
    }
}
