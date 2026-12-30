pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

ApplicationWindow {
    id: window
    property var locations
    required property string diagnostic
    required property string location
    required property url folder
    title: "ChessAnalyze"
    visible: true
    color: Style.mist
    width: 540
    minimumWidth: 410
    minimumHeight: 340
    height: Math.max(minimumHeight, content.implicitHeight + 48)
    LibraryPopup {
        id: recovery
        locations: window.locations
        recovery: true
    }
    Shortcut { sequence: "Escape"; enabled: !recovery.visible; onActivated: window.close() }
    Shortcut { sequence: "Ctrl+Q"; onActivated: window.close() }
    ColumnLayout {
        id: content
        anchors.fill: parent
        anchors.margins: 24
        spacing: 13
        RowLayout {
            Image { source: Style.image("logo"); sourceSize: Qt.size(34, 34) }
            LabelText {
                Layout.fillWidth: true
                text: "Не удалось открыть библиотеку"
                wrapMode: Text.Wrap
                font.pixelSize: 19; font.weight: Font.Bold
            }
        }
        LabelText {
            Layout.fillWidth: true
            objectName: "diagnostic"
            wrapMode: Text.Wrap
            text: window.diagnostic
            color: Style.warn
        }
        LabelText {
            Layout.fillWidth: true
            text: window.location
            wrapMode: Text.WrapAnywhere
            font.pixelSize: 13
        }
        LabelText {
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            color: Style.secondary
            text: "Проверьте доступ к папке и свободное место. Можно открыть другую библиотеку или восстановить копию в отдельной папке."
        }
        RowLayout {
            Layout.fillWidth: true
            ActionButton {
                text: "Папка данных"
                visible: !!window.folder.toString()
                symbol: "folder"; tone: "outline"
                onClicked: Qt.openUrlExternally(window.folder)
            }
            Item { Layout.fillWidth: true }
            ActionButton {
                visible: !!window.locations
                compact: true; text: "Повторить"
                objectName: "retryLibrary"
                onClicked: window.locations.retry()
            }
            ActionButton { text: "Закрыть"; compact: true; onClicked: window.close() }
        }
        ActionButton {
            visible: !!window.locations
            text: "Выбрать или восстановить библиотеку"
            tone: "primary"; objectName: "recoverLibrary"
            Layout.fillWidth: true
            onClicked: recovery.open()
        }
    }
}
