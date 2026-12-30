pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts

ColumnLayout {
    id: preview
    required property var model
    required property var lab
    readonly property var current: model.state
    readonly property var pos: current.position
    readonly property bool ready: !!pos.ply
    readonly property string line: !pos.preview ? "game" : pos.responding ? "reply" : "best"
    readonly property int length: ready && pos.preview ? (pos.responding ? pos.response : pos.line).length : 0
    property bool flipped: false
    spacing: 7

    function step(delta) {
        if (ready && pos.preview) model.show(line, Math.max(0, pos.branch + delta))
    }
    function back() {
        if (!pos.preview) return false
        model.show("game", 0)
        return true
    }
    LabelText {
        Layout.fillWidth: true
        Layout.fillHeight: true
        visible: !preview.ready
        horizontalAlignment: Text.AlignHCenter; wrapMode: Text.Wrap
        text: preview.current.error || ""
        color: Style.secondary
    }
    ActionButton {
        Layout.alignment: Qt.AlignHCenter
        visible: !!preview.current.error
        text: "Обновить"
        tone: "outline"
        onClicked: preview.lab.refresh()
    }
    RowLayout {
        Layout.fillWidth: true
        visible: preview.ready
        LabelText {
            Layout.fillWidth: true
            font.pixelSize: 15; font.weight: Font.Bold
            text: !preview.ready ? "" : preview.line === "game" ? "Сыграно  ·  " + preview.pos.played :
                  (preview.line === "reply" ? "Ответ" : "Вместо") + "  ·  " +
                  (preview.pos.branch ? preview.pos.shown : preview.line === "reply" ?
                   "после " + preview.pos.played : "до " + preview.pos.played)
        }
        LabelText {
            visible: preview.length > 0
            text: preview.pos.branch + " / " + preview.length
            color: Style.secondary; font.pixelSize: 12
        }
        ActionButton {
            objectName: "previewFlip"
            symbol: "flip"; tip: "Перевернуть доску"
            compact: true
            onClicked: preview.flipped = !preview.flipped
        }
    }
    Item {
        Layout.fillHeight: true; Layout.fillWidth: true
        visible: preview.ready
        Loader {
            anchors.centerIn: parent
            width: Math.floor(Math.min(parent.width, parent.height) / 8) * 8
            height: width
            active: preview.ready
            sourceComponent: Board {
                objectName: "repeatBoard"
                readOnly: true
                desk: QtObject {
                    readonly property var position: preview.ready ? preview.pos : ({pieces: [], last: [], arrows: []})
                    readonly property bool flipped: preview.current.flipped !== preview.flipped
                    readonly property bool categories: true
                    readonly property bool motion: false
                }
            }
        }
    }
    RowLayout {
        Layout.alignment: Qt.AlignHCenter
        visible: preview.ready
        spacing: 4
        ActionButton {
            objectName: "previewPrev"
            symbol: "prev"; tip: "Предыдущий шаг"
            tone: "outline"; compact: true
            enabled: preview.pos.branch > 0
            onClicked: preview.step(-1)
        }
        Repeater {
            model: ["game", "reply", "best"]
            delegate: ActionButton {
                required property string modelData
                objectName: "preview_" + modelData
                compact: true
                text: modelData === "game" ? "Партия" : modelData === "reply" ? "Ответ" : "Вместо"
                tone: preview.line === modelData ? "primary" : "outline"
                enabled: modelData === "game" || !!(modelData === "reply" ? preview.pos.response?.length : preview.pos.line?.length)
                Accessible.checked: preview.line === modelData
                onClicked: preview.model.show(modelData, 0)
            }
        }
        ActionButton {
            objectName: "previewNext"
            enabled: preview.length > 0 && !preview.pos.atEnd
            symbol: "next"; tip: "Следующий шаг"
            tone: "outline"; compact: true
            onClicked: preview.step(1)
        }
    }
    LabelText {
        Layout.fillWidth: true
        horizontalAlignment: Text.AlignHCenter
        visible: preview.ready
        font.pixelSize: 13; color: Style.secondary
        text: !preview.ready ? "" : preview.line === "game" ?
              (preview.pos.actualNext ? "В партии дальше  ·  " + preview.pos.actualNext : "Конец партии") :
              (preview.line === "reply" ? "Ответ соперника" : "Вариант игрока") +
              (preview.pos.atEnd ? "  ·  конец линии" : "  ·  далее " +
               (preview.line === "reply" ? preview.pos.response : preview.pos.line)[preview.pos.branch])
    }
}
