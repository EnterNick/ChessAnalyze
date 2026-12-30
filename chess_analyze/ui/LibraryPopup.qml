pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import QtQuick.Dialogs as Files

PanelPopup {
    id: view
    parent: Overlay.overlay
    required property var locations
    property bool recovery: false
    readonly property var state: locations ? locations.state : ({preview:{}, backups:[], recent:[], path:""})
    readonly property var selection: state.preview
    title: selection.path ? (selection.snapshot ? "Восстановить копию" : "Сменить библиотеку") : "Библиотека"
    objectName: "libraryManager"
    preferredWidth: 578
    onOpened: if (locations) locations.refresh()
    Files.FolderDialog {
        id: folder
        title: "Выберите папку с файлом library.sqlite3"
        onAccepted: view.locations.inspect(selectedFolder, false)
    }
    Files.FileDialog {
        id: backup
        title: "Выберите резервную копию библиотеки"
        nameFilters: ["Библиотека SQLite (*.sqlite3 *.db *.sqlite)", "Все файлы (*)"]
        onAccepted: view.locations.inspect(selectedFile, true)
    }
    LabelText {
        Layout.fillWidth: true
        text: view.selection.path ? ("Партий  " + view.selection.games + "     ·     " + view.selection.date) :
              view.recovery ? "Папка с ошибкой" : ("Партий в библиотеке  " + view.state.count)
        font.weight: Font.DemiBold
    }
    LabelText {
        Layout.fillWidth: true
        objectName: "libraryPath"
        text: view.selection.path || view.state.path
        wrapMode: Text.WrapAnywhere; font.pixelSize: 13; color: Style.secondary
    }
    LabelText {
        Layout.fillWidth: true; wrapMode: Text.Wrap
        visible: !!view.state.error; color: Style.warn
        objectName: "libraryProblem"; text: view.state.error || ""
    }
    LabelText {
        Layout.fillWidth: true; wrapMode: Text.Wrap
        visible: !!view.selection.path
        text: view.selection.snapshot ?
              "Проверка пройдена. Создадим отдельную папку в " + view.state.destination +
              ". Текущая библиотека и исходная копия сохранятся." :
              "Откроется выбранная библиотека. Партии и настройки обеих библиотек останутся раздельными."
    }
    LabelText {
        Layout.fillWidth: true; wrapMode: Text.Wrap
        visible: !!view.state.explicit
        text: "При следующем запуске с параметром --data-dir откроется указанная в нём папка."
        font.pixelSize: 12; color: Style.secondary
    }
    RowLayout {
        visible: !!view.selection.path
        Layout.fillWidth: true
        ActionButton { text: "Назад"; onClicked: view.locations.refresh() }
        Item { Layout.fillWidth: true }
        ActionButton {
            text: view.selection.snapshot ? "Восстановить и открыть" : "Открыть библиотеку"
            objectName: "libraryConfirm"; tone: "primary"
            onClicked: view.locations.confirm()
        }
    }
    ColumnLayout {
        visible: !view.selection.path
        Layout.fillWidth: true
        spacing: 12
        GridLayout {
            columns: view.width < 512 ? 1 : 2
            Layout.fillWidth: true
            rowSpacing: 8; columnSpacing: 8
            ActionButton {
                text: "Выбрать папку"; symbol: "folder"; tone: "outline"
                objectName: "chooseLibrary"; Layout.fillWidth: true
                onClicked: folder.open()
            }
            ActionButton {
                text: "Восстановить из копии"; symbol: "archive"; tone: "accent"
                objectName: "selectBackup"; Layout.fillWidth: true
                onClicked: backup.open()
            }
        }
        LabelText {
            visible: view.state.recent.length > 0
            text: "Другие библиотеки"; font.weight: Font.DemiBold
        }
        Repeater {
            model: view.state.recent
            delegate: ActionButton {
                required property var modelData
                required property int index
                Layout.fillWidth: true; Layout.preferredWidth: 180
                objectName: "previousLibrary" + index
                text: modelData.games + "  ·  " + modelData.path
                tip: modelData.path; symbol: "folder"; compact: true; tone: "outline"
                onClicked: view.locations.select(modelData.path, false)
            }
        }
        LabelText {
            visible: view.state.backups.length > 0
            text: "Последние копии"; font.weight: Font.DemiBold
        }
        Repeater {
            model: view.state.backups
            delegate: ActionButton {
                required property var modelData
                required property int index
                Layout.fillWidth: true; Layout.preferredWidth: 180
                objectName: "recentBackup" + index
                text: modelData.date + (modelData.name.includes(".before-") ? "  ·  До обновления" : "  ·  Резервная копия")
                tip: modelData.path; symbol: "archive"; compact: true; tone: "outline"
                onClicked: view.locations.select(modelData.path, true)
            }
        }
        LabelText {
            visible: !view.state.backups.length && !view.state.recent.length
            text: "В папке библиотеки хранится файл library.sqlite3. Для переноса на другое устройство сначала создайте копию в настройках."
            Layout.fillWidth: true; wrapMode: Text.Wrap; font.pixelSize: 13; color: Style.secondary
        }
    }
}
