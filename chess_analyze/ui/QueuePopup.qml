pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts

PanelPopup {
    id: plan
    required property var desk
    property var preview: ({})
    readonly property var engine: desk.runner.state
    readonly property var budget: engine.budget
    signal configure()
    signal started()
    title: desk.lab.status.selected ? "Разобрать отмеченные" : "Разобрать всю выборку"
    onOpened: preview = desk.lab.plan()
    LabelText {
        Layout.fillWidth: true; wrapMode: Text.Wrap
        text: "Выбрано партий — " + (plan.preview.total || 0) +
              ". Готовых с этими параметрами — " + (plan.preview.ready || 0) +
              ", уже в очереди — " + (plan.preview.queued || 0) + "."
        color: Style.secondary
    }
    Rectangle {
        Layout.fillWidth: true
        implicitHeight: 82; radius: 11; color: Style.hint
        Column {
            anchors.verticalCenter: parent.verticalCenter
            x: 14; width: parent.width - 28
            spacing: 4
            LabelText {
                text: "Новых заданий  ·  " + (plan.preview.count || 0)
                color: Style.accent; font.pixelSize: 18; font.weight: Font.Bold
            }
            LabelText {
                width: parent.width
                text: "Позиций в партиях  ·  " + Style.count(plan.preview.positions || 0)
                color: Style.secondary
            }
        }
    }
    RowLayout {
        Layout.fillWidth: true
        LabelText {
            Layout.fillWidth: true
            text: plan.engine.name || "Stockfish"
            font.pixelSize: 17; font.weight: Font.DemiBold
        }
        ActionButton {
            objectName: "queueSettings"
            compact: true; symbol: "tune"; text: "Настроить"
            enabled: !plan.engine.busy
            onClicked: { plan.close(); plan.configure() }
        }
    }
    RowLayout {
        Layout.fillWidth: true
        Choice {
            objectName: "queueLimit"
            Layout.preferredWidth: 168
            readonly property var sizes: [10000,30000,100000,300000,1000000,3000000,10000000]
            model: sizes.map(n => Style.count(n) + " узл.")
            enabled: !plan.engine.busy
            currentIndex: sizes.indexOf(plan.budget.nodes)
            onActivated: i => {
                plan.desk.runner.setLimits(sizes[i], plan.budget.threads, plan.budget.hash_mb)
                plan.preview = plan.desk.lab.plan()
            }
        }
        LabelText {
            text: plan.budget.threads + " пот.  ·  " + plan.budget.hash_mb + " МиБ"
            color: Style.secondary; font.pixelSize: 13
        }
    }
    LabelText {
        Layout.fillWidth: true; wrapMode: Text.Wrap
        text: plan.engine.path ?
               "Лимит узлов на позицию общий с разбором партии. Сохранённые позиции повторно не рассчитываются. Поиск на открытой доске получает приоритет." :
               "Укажите путь к Stockfish в настройках."
        color: plan.engine.path ? Style.secondary : Style.warn; font.pixelSize: 13
    }
    RowLayout {
        Layout.alignment: Qt.AlignRight
        ActionButton { text: "Отмена"; onClicked: plan.close() }
        ActionButton {
            objectName: "queueStart"
            text: plan.preview.count ? "Запустить очередь" : "Продолжить"
            tone: "primary"; symbol: "play"
            enabled: !!plan.engine.path && (plan.preview.count > 0 ||
                     (plan.preview.queued > 0 && plan.desk.queue.state.paused))
            onClicked: {
                plan.desk.lab.enqueue()
                plan.close()
                plan.started()
            }
        }
    }
}
