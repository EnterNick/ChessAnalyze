pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import QtQuick.Dialogs as Files

Popup {
    id: config
    parent: Overlay.overlay
    required property var desk
    signal confirmClear()
    signal versions()
    signal manage()
    readonly property var state: desk.runner.state
    readonly property var nodeLimits: [10000, 30000, 100000, 300000, 1000000, 3000000, 10000000]
    readonly property var threadLimits: [1,2,3,4,6,8,12,16]
    readonly property var hashLimits: [16,32,64,128,256,512,1024]
    readonly property bool samePath: pathField.text === state.path
    property var launcher: ({})
    property string diagnostic: ""
    property bool invalid: false
    property bool waiting: false
    objectName: "settings"
    width: Math.min(524, parent.width - 30)
    height: Math.min(parent.height - 30, body.implicitHeight + 48)
    anchors.centerIn: parent
    padding: 24
    focus: true
    modal: true
    dim: true
    background: Rectangle { radius: 16; color: "white" }
    Overlay.modal: Rectangle { color: "#510b2239" }
    onOpened: {
        launcher = desk.menuAction("")
        pathField.text = state.pendingPath || state.path
        nodes.currentIndex = nodeLimits.indexOf(state.budget.nodes)
        threads.currentIndex = threadLimits.indexOf(state.budget.threads)
        hash.currentIndex = hashLimits.indexOf(state.budget.hash_mb)
        diagnostic = ""
        waiting = false
        scroll.contentY = 0
    }

    Connections {
        target: config.desk.runner
        function onNotice(message, error) {
            if (config.waiting) {
                config.diagnostic = message
                config.invalid = error
                config.waiting = false
                if (!error) pathField.text = config.state.path
            }
        }
    }

    Files.FileDialog {
        id: engineDialog
        title: "Выберите исполняемый файл Stockfish"
        nameFilters: Qt.platform.os === "windows" ? ["Программы (*.exe)"] : ["Все файлы (*)"]
        onAccepted: {
            pathField.text = config.desk.filePath(selectedFile)
            config.diagnostic = ""
        }
    }
    contentItem: Flickable {
        id: scroll
        clip: true
        contentWidth: width
        contentHeight: body.implicitHeight
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar { width: 5 }
        ColumnLayout {
            id: body
            width: parent.width
            spacing: config.height < 720 ? 9 : 12
            RowLayout {
                Layout.fillWidth: true
                LabelText {
                    text: "Настройки"
                    font.pixelSize: 22
                    font.weight: Font.Bold
                    Layout.fillWidth: true
                }
                ActionButton { compact: true; symbol: "close"; tip: "Закрыть"; onClicked: config.close() }
            }
            RowLayout {
                Layout.fillWidth: true
                ActionButton {
                    text: "Библиотека"; compact: true
                    symbol: "archive"; tone: "outline"
                    objectName: "manageLibraries"; Layout.fillWidth: true
                    onClicked: config.manage()
                }
                ActionButton {
                    text: "Обновления"; compact: true
                    symbol: "refresh"; tone: config.desk.updates.state.version ? "accent" : "outline"
                    objectName: "showUpdates"; Layout.fillWidth: true
                    onClicked: config.versions()
                }
            }
            RowLayout {
                Layout.fillWidth: true
                LabelText {
                    Layout.fillWidth: true
                    text: !config.state.path ? "Локальный Stockfish" :
                          config.state.builtin ? "Встроенный Stockfish" : "Свой движок"
                    font.weight: Font.DemiBold
                }
                ActionButton {
                    objectName: "builtinEngine"
                    visible: !!config.state.bundledPath && pathField.text !== config.state.bundledPath
                    enabled: !config.state.busy
                    compact: true; text: "Встроенный"; tone: "accent"
                    onClicked: {
                        pathField.text = config.state.bundledPath
                        config.waiting = true
                        config.desk.runner.verify(pathField.text)
                    }
                }
            }
            RowLayout {
                Layout.fillWidth: true
                Field {
                    id: pathField
                    objectName: "enginePath"
                    enabled: !config.state.busy
                    placeholderText: "Путь к файлу Stockfish"
                    Accessible.name: placeholderText
                    implicitWidth: 140
                    Layout.fillWidth: true
                    font.pixelSize: 13
                    onTextEdited: config.diagnostic = ""
                }
                ActionButton {
                    enabled: !config.state.busy
                    symbol: "folder"; tone: "outline"; tip: "Выбрать файл"
                    onClicked: engineDialog.open()
                }
            }
            RowLayout {
                Layout.fillWidth: true
                ActionButton {
                    compact: true; tone: "accent"
                    objectName: "verifyEngine"
                    text: config.state.testing ? "Остановить" : "Проверить и выбрать"
                    enabled: !!pathField.text && (!config.state.busy || config.state.testing)
                    onClicked: {
                        if (config.state.testing) config.desk.runner.stop()
                        else {
                            config.waiting = true
                            config.desk.runner.verify(pathField.text)
                        }
                    }
                }
                Item { Layout.fillWidth: true }
                ActionButton {
                    compact: true; symbol: "download"; text: "Сайт Stockfish"
                    onClicked: Qt.openUrlExternally("https://stockfishchess.org/download/")
                }
            }
            LabelText {
                Layout.fillWidth: true
                font.pixelSize: 12
                wrapMode: Text.Wrap
                color: config.diagnostic && config.invalid ? Style.warn : Style.secondary
                text: config.diagnostic || (config.state.testing ? "Проверка движка…" :
                      config.state.pendingPath ? "Подтвердите прежний путь только для доверенного движка." :
                      "Выбирайте только доверенный файл. При проверке он будет запущен на вашем компьютере.")
            }
            Rectangle { Layout.fillWidth: true; height: 1; color: Style.line }
            LabelText { text: "Параметры разбора"; font.weight: Font.DemiBold }
            GridLayout {
                Layout.fillWidth: true
                enabled: !config.state.busy
                columns: 3
                columnSpacing: 10
                rowSpacing: 6
                LabelText { font.pixelSize: 12; color: Style.secondary; text: "Узлов на позицию" }
                LabelText { font.pixelSize: 12; color: Style.secondary; text: "Потоки" }
                LabelText { font.pixelSize: 12; color: Style.secondary; text: "Хэш, МиБ" }
                Choice {
                    id: nodes
                    objectName: "nodes"
                    Layout.fillWidth: true
                    Layout.preferredWidth: 178
                    model: config.nodeLimits.map(x => Style.count(x))
                }
                Choice {
                    id: threads
                    objectName: "threads"
                    Layout.fillWidth: true
                    Layout.preferredWidth: 102
                    model: config.threadLimits
                }
                Choice {
                    id: hash
                    objectName: "hash"
                    Layout.fillWidth: true
                    Layout.preferredWidth: 108
                    model: config.hashLimits
                }
            }
            LabelText {
                text: "Больше узлов — дольше поиск. Для новых параметров сохранится отдельный отчёт."
                font.pixelSize: 12
                wrapMode: Text.Wrap
                color: Style.secondary
                Layout.fillWidth: true
            }
            GridLayout {
                Layout.fillWidth: true
                columns: width < 380 ? 1 : 2
                columnSpacing: 12
                OptionCheck {
                    objectName: "showCategories"
                    text: "Категории и пояснения"
                    checked: config.desk.categories
                    onToggled: config.desk.setCategories(checked)
                }
                OptionCheck {
                    objectName: "gradingV2"
                    text: "Оценка ходов 1.10 · β"
                    checked: config.desk.gradingV2
                    enabled: !config.state.busy
                    onToggled: config.desk.setGradingV2(checked)
                }
            }
            ColumnLayout {
                visible: config.desk.gradingV2
                Layout.fillWidth: true
                spacing: 4
                LabelText {
                    text: "Новая шкала учитывает ожидаемые очки и изменение позиции. Она сразу применяется к сохранённым отчётам и статистике."
                    font.pixelSize: 12; color: Style.secondary
                    Layout.fillWidth: true; wrapMode: Text.Wrap
                }
                OptionCheck {
                    objectName: "automaticChecks"
                    text: "Проверять спорные ходы после разбора"
                    checked: config.desk.automaticChecks
                    enabled: !config.state.busy
                    onToggled: config.desk.setAutomaticChecks(checked)
                }
                LabelText {
                    text: "Дополнительно до 15% узлов новой партии. Вручную можно проверить ход через «Почему?»."
                    font.pixelSize: 12; color: Style.secondary
                    Layout.fillWidth: true; wrapMode: Text.Wrap
                }
            }
            RowLayout {
                Layout.fillWidth: true
                OptionCheck {
                    id: animate
                    text: "Анимация ходов"
                    checked: config.desk.motion
                    font.family: Style.family
                    font.pixelSize: 13
                    palette.windowText: Style.ink
                    palette.highlight: Style.accent
                    onToggled: config.desk.setMotion(checked)
                }
                Item { Layout.fillWidth: true }
                ActionButton {
                    text: "Очистить кэш"; symbol: "trash"; compact: true
                    enabled: !config.desk.shelf.state.busy
                    onClicked: config.confirmClear()
                }
            }

            RowLayout {
                Layout.fillWidth: true
                ActionButton {
                    text: "Копия библиотеки"; compact: true
                    symbol: "archive"; tone: "outline"
                    objectName: "backup"
                    onClicked: config.desk.backup()
                }
                Item { Layout.fillWidth: true }
                ActionButton {
                    text: "Папка данных"; compact: true
                    symbol: "folder"; tone: "outline"
                    enabled: !!config.desk.dataDirectory.toString()
                    onClicked: Qt.openUrlExternally(config.desk.dataDirectory)
                }
            }
            ActionButton {
                objectName: "menuLauncher"
                visible: !!config.launcher.action
                compact: true; tone: "outline"; Layout.fillWidth: true
                text: config.launcher.action === "add" ? "Добавить в меню приложений" :
                      config.launcher.action === "move" ? "Обновить ярлык в меню" : "Убрать из меню приложений"
                onClicked: config.launcher = config.desk.menuAction(config.launcher.action)
            }
            LabelText {
                visible: !!config.launcher.error
                Layout.fillWidth: true; wrapMode: Text.Wrap
                font.pixelSize: 13; color: Style.warn
                text: config.launcher.error || ""
            }
            LabelText {
                visible: !!config.desk.migrationBackup
                Layout.fillWidth: true; wrapMode: Text.WrapAnywhere
                font.pixelSize: 12; color: Style.secondary
                text: "Копия до обновления — " + config.desk.migrationBackup
            }
            Rectangle { Layout.fillWidth: true; height: 1; color: Style.line }
            RowLayout {
                Layout.fillWidth: true
                LabelText {
                    Layout.fillWidth: true
                    text: "ChessAnalyze " + config.desk.version + "\nНезависимый проект, не связан с Chess.com или Lichess."
                    wrapMode: Text.Wrap
                    font.pixelSize: 12
                    color: Style.secondary
                }
                ActionButton {
                    objectName: "applyLimits"
                    tone: "primary"; text: "Применить"
                    enabled: !config.state.busy && config.samePath
                    onClicked: {
                        config.desk.runner.setLimits(config.nodeLimits[nodes.currentIndex],
                                         config.threadLimits[threads.currentIndex],
                                         config.hashLimits[hash.currentIndex])
                        config.close()
                    }
                }
            }
        }
    }
}
