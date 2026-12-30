pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts

RowLayout {
    id: bar
    required property var desk
    required property var playback
    readonly property var pos: desk.position
    readonly property var tree: desk.study
    readonly property bool fork: pos.study && !pos.temporary && tree.children.length > 1
    readonly property bool compact: width < 406
    spacing: 4
    implicitHeight: 40

    ActionButton {
        Layout.fillWidth: true
        objectName: "seekStart"
        compact: bar.compact
        symbol: "first"
        tip: "В начало (Home)"
        enabled: !bar.pos.atStart
        onClicked: bar.desk.seek(false)
    }
    ActionButton {
        Layout.fillWidth: true
        symbol: "prev"
        objectName: "stepBack"
        compact: bar.compact
        tip: bar.pos.subset?.count ? "Предыдущий ход этой категории (←)" : "Предыдущий ход (←)"
        enabled: !bar.pos.atStart
        onClicked: bar.desk.step(-1)
    }
    ActionButton {
        Layout.preferredWidth: bar.compact ? 38 : 58
        compact: bar.compact
        objectName: "play"
        tone: "accent"
        symbol: bar.playback.running ? "pause" : "play"
        tip: bar.playback.running ? "Пауза (пробел)" : "Автопросмотр (пробел)"
        onClicked: bar.playback.toggle()
    }
    ActionButton {
        Layout.fillWidth: true
        symbol: "next"
        objectName: "stepForward"
        compact: bar.compact
        text: !bar.fork && bar.pos.preview && !bar.pos.atEnd && bar.width >= 345 ? bar.tree.next : ""
        tip: bar.pos.atEnd ? "Конец линии" : bar.pos.subset?.count ? "Следующий ход этой категории (→)" :
             "Следующий ход (→) · " + bar.desk.study.next
        enabled: !bar.pos.atEnd
        onClicked: bar.desk.step(1)
    }
    Choice {
        objectName: "nextChoices"
        visible: bar.fork
        implicitWidth: bar.compact ? 106 : 134
        implicitHeight: bar.compact ? 32 : 38
        model: bar.fork ? bar.tree.children : []
        textRole: "title"
        currentIndex: model.findIndex(row => row.title === bar.tree.next)
        Accessible.name: "Следующий ход. " + currentText
        onActivated: i => {
            bar.playback.stop()
            bar.desk.visit(model[i].id)
            bar.forceActiveFocus()
        }
    }
    ActionButton {
        Layout.fillWidth: true
        compact: bar.compact
        symbol: "last"
        objectName: "seekEnd"
        tip: "В конец (End)"
        enabled: !bar.pos.atEnd
        onClicked: bar.desk.seek(true)
    }
}
