pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts

PanelPopup {
    id: preview
    required property var manager
    readonly property var state: manager.state
    title: state.busy ? "Чтение PGN…" : "Импорт партий"
    onClosed: manager.cancel()
    LabelText {
        Layout.fillWidth: true; wrapMode: Text.Wrap
        color: Style.secondary
        text: preview.state.busy ? "Проверяем результаты и допустимость ходов…" :
            "В файле найдено записей — " + preview.state.total + ". Сохраним только новые завершённые партии."
    }
    BulkSummary { Layout.fillWidth: true; visible: !preview.state.busy; stats: preview.state }
    Repeater {
        model: preview.state.issues
        delegate: LabelText {
            required property string modelData
            Layout.fillWidth: true; wrapMode: Text.Wrap
            text: modelData; color: Style.warn; font.pixelSize: 13
        }
    }
    RowLayout {
        Layout.alignment: Qt.AlignRight
        ActionButton { text: "Закрыть"; onClicked: preview.close() }
        ActionButton {
            objectName: "importCommit"
            text: "Добавить  ·  " + preview.state.fresh
            tone: "primary"
            enabled: !preview.state.busy && preview.state.fresh > 0
            onClicked: { preview.manager.commit(); if (!preview.state.total) preview.close() }
        }
    }
}
