pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import QtQuick.Dialogs as Files

PanelPopup {
    id: view
    parent: Overlay.overlay
    required property var desk
    readonly property var service: desk.updates
    readonly property var state: service.state
    readonly property bool available: state.phase === "available"
    readonly property bool ready: state.phase === "ready"
    readonly property bool loading: state.phase === "loading"
    readonly property bool waiting: state.phase === "waiting"
    readonly property bool running: desk.runner.state.busy || desk.shelf.state.busy || desk.importer.state.busy ||
                                    desk.probe.state.busy
    readonly property string titleLine: {
        switch (state.phase) {
        case "checking": return "Проверяем GitHub…"
        case "reading": return "Проверяем подпись…"
        case "resuming": return "Проверяем загрузки…"
        case "available": return "Доступна версия " + state.version
        case "loading": return "Загрузка " + state.version + "   ·   " + state.progress + "%"
        case "ready": return "Версия " + state.version + " готова"
        case "waiting": return "Обновление после завершения работы"
        case "preparing": return "Подготовка к установке…"
        case "restarting": return "Перезапуск ChessAnalyze…"
        default: return "ChessAnalyze " + desk.version
        }
    }
    preferredWidth: 556
    title: "Обновления"
    objectName: "updates"
    onOpened: service.later()

    Files.FileDialog {
        id: file
        title: "Открыть описание подписанного выпуска"
        nameFilters: ["Выпуск ChessAnalyze (updates.json)"]
        onAccepted: view.service.inspect(selectedFile)
    }

    RowLayout {
        Layout.fillWidth: true
        spacing: 13
        Image { source: Style.image("logo"); sourceSize: Qt.size(48, 48) }
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 3
            LabelText {
                Layout.fillWidth: true
                objectName: "updateStatus"
                text: view.titleLine; wrapMode: Text.Wrap
                font.pixelSize: 17; font.weight: Font.DemiBold
            }
            LabelText {
                Layout.fillWidth: true
                text: [view.state.label, view.state.version ? "Сейчас " + view.desk.version : "",
                       view.state.size].filter(Boolean).join("   ·   ")
                wrapMode: Text.Wrap; color: Style.secondary; font.pixelSize: 13
            }
        }
    }
    ProgressBar {
        visible: view.loading || view.state.phase === "preparing"
        Layout.fillWidth: true
        from: 0; to: 100; value: view.state.progress
        indeterminate: !view.loading
        palette.highlight: Style.accent
    }
    LabelText {
        Layout.fillWidth: true; wrapMode: Text.Wrap
        text: view.state.message
        visible: !!text
        objectName: "updateMessage"
        color: view.state.error ? Style.warn : Style.secondary
    }
    Repeater {
        model: view.state.notes
        delegate: LabelText {
            required property string modelData
            Layout.fillWidth: true
            text: "•  " + modelData
            wrapMode: Text.Wrap; font.pixelSize: 13
        }
    }
    LabelText {
        Layout.fillWidth: true
        visible: view.available && !view.state.managed
        wrapMode: Text.WrapAnywhere; font.pixelSize: 13; color: Style.secondary
        text: "Скачайте на странице выпуска файл " + view.state.file + ". Библиотека сохранится."
    }
    LabelText {
        Layout.fillWidth: true; wrapMode: Text.Wrap; font.pixelSize: 13
        color: Style.secondary
        visible: view.ready && view.running
        text: "После текущей задачи сохраним очередь, сделаем копию библиотеки и перезапустим ChessAnalyze."
    }
    RowLayout {
        Layout.fillWidth: true
        visible: view.ready || view.available || view.loading || view.waiting
        ActionButton {
            text: "Позже"; compact: true
            visible: !view.loading && !view.waiting
            onClicked: { view.service.later(); view.close() }
        }
        Item { Layout.fillWidth: true }
        ActionButton {
            objectName: "updateAction"
            compact: view.width < 460
            tone: view.loading || view.waiting ? "outline" : "primary"
            symbol: view.loading || view.waiting ? "close" : view.ready ? "refresh" : "download"
            text: view.loading ? "Отменить загрузку" : view.waiting ? "Отложить установку" :
                  view.ready ? (view.running ? "Обновить после партии" : "Обновить и перезапустить") :
                  view.state.managed ? "Скачать обновление" : "Открыть выпуск"
            onClicked: {
                if (view.loading || view.waiting) view.service.cancel()
                else if (view.ready) { view.close(); view.service.install() }
                else if (view.state.managed) view.service.download()
                else Qt.openUrlExternally(view.state.page)
            }
        }
    }
    RowLayout {
        Layout.fillWidth: true
        ActionButton {
            objectName: "checkUpdates"
            compact: true
            symbol: "refresh"; text: "Проверить обновления"
            tone: view.state.version ? "outline" : "primary"
            enabled: !view.state.busy
            onClicked: view.service.check()
        }
        Item { Layout.fillWidth: true }
        ActionButton {
            text: view.width >= 490 ? "История версий" : "История"
            compact: true
            onClicked: Qt.openUrlExternally(view.state.history)
        }
        ActionButton {
            objectName: "openUpdateFile"
            visible: view.state.managed; enabled: !view.state.busy
            compact: true; symbol: "folder"; tone: "outline"
            tip: "Выбрать локальный выпуск (updates.json)"
            onClicked: file.open()
        }
    }
    Rectangle { Layout.fillWidth: true; height: 1; color: Style.line }
    LabelText { text: "Канал выпусков"; font.weight: Font.DemiBold }
    TabPair {
        Layout.fillWidth: true
        firstLabel: "Стабильный"; secondLabel: "С бета-версиями"
        second: view.state.beta
        enabled: !view.state.busy
        onSelected: beta => view.service.option("beta", beta)
    }
    ColumnLayout {
        Layout.fillWidth: true
        spacing: 0
        OptionCheck {
            text: "Проверять GitHub раз в сутки"
            objectName: "automaticUpdates"
            enabled: !view.state.busy
            checked: view.state.automatic
            font.family: Style.family; font.pixelSize: 14
            palette.windowText: Style.ink; palette.highlight: Style.accent
            onToggled: view.service.option("automatic", checked)
        }
        OptionCheck {
            text: "Загружать обновления в фоне"
            objectName: "automaticDownload"
            enabled: !view.state.busy && view.state.automatic
            visible: view.state.managed
            checked: view.state.download
            font.family: Style.family; font.pixelSize: 14
            palette.windowText: Style.ink; palette.highlight: Style.accent
            onToggled: view.service.option("download", checked)
        }
    }
    LabelText {
        Layout.fillWidth: true
        text: (view.state.checked ? "Последняя проверка  " + view.state.checked + "\n" : "") +
              "В запрос не входят ники, партии и пути к файлам. " +
              (view.state.managed ? "Для установки нужно подтверждение." :
               "Для этой сборки доступна ручная установка.")
        font.pixelSize: 12; color: Style.secondary; wrapMode: Text.Wrap
    }
}
