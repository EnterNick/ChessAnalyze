pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts

Item {
    id: tabs
    required property int current
    required property bool collapsed
    required property int remaining
    signal navigate(int index)
    readonly property var labels: ["Разбор","Архив","Статистика","Дебюты"]
    implicitWidth: collapsed ? 137 : links.implicitWidth
    implicitHeight: 38
    RowLayout {
        id: links
        visible: !tabs.collapsed
        spacing: 3
        anchors.verticalCenter: parent.verticalCenter
        Repeater {
            model: tabs.labels
            delegate: ActionButton {
                required property string modelData
                required property int index
                objectName: "page_" + index
                compact: true
                text: modelData + (index === 1 && tabs.remaining ? "  " + tabs.remaining : "")
                tone: tabs.current === index ? "accent" : "ghost"
                Accessible.checked: tabs.current === index
                tip: modelData + "  (Ctrl+" + (index+1) + ")"
                onClicked: tabs.navigate(index)
            }
        }
    }
    Choice {
        id: compact
        objectName: "pages"
        visible: tabs.collapsed
        anchors.fill: parent
        currentIndex: tabs.current
        model: tabs.labels
        onActivated: i => { tabs.navigate(i); tabs.forceActiveFocus() }
    }
}
