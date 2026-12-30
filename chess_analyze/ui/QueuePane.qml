pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Rectangle {
    id: pane
    required property var desk
    readonly property var queue: desk.queue
    readonly property var stats: queue.state
    readonly property var runner: desk.runner.state
    color: Style.paper; radius: 14
    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 16
        spacing: 10
        RowLayout {
            Layout.fillWidth: true
            LabelText {
                text: "Очередь"; Layout.fillWidth: true
                font.pixelSize: 18; font.weight: Font.Bold
            }
            ActionButton {
                objectName: "queueResume"
                visible: pane.stats.remaining > 0
                enabled: !pane.runner.stopping && !pane.stats.deferred
                text: pane.stats.deferred ? "Обновление" : pane.stats.paused ? "Продолжить" : "Пауза"
                tone: pane.stats.paused ? "accent" : "outline"
                compact: true
                symbol: pane.stats.paused ? "play" : "pause"
                onClicked: pane.stats.paused ? pane.queue.resume() : pane.queue.pause()
            }
        }
        LabelText {
            Layout.fillWidth: true
            visible: pane.stats.total > 0
            text: "Готово " + pane.stats.done + " из " + pane.stats.total + "  ·  Ошибок " + pane.stats.failed
            font.pixelSize: 13; color: Style.secondary
        }
        Rectangle {
            visible: pane.stats.total > 0
            Layout.fillWidth: true
            height: 6; radius: 3; color: Style.line
            Rectangle {
                height: 6; radius: 3; color: Style.accent
                width: parent.width * pane.stats.done / Math.max(1,pane.stats.total)
            }
        }
        LabelText {
            Layout.fillWidth: true
            text: pane.stats.remaining ? pane.stats.paused ? "Приостановлено" :
                  pane.desk.probe.state.busy ? "Приоритет у позиции на доске" :
                  !pane.runner.queued && pane.runner.busy ? "Ожидает освобождения движка" :
                  pane.runner.queued ? "Текущая партия  ·  " + pane.runner.count + " / " + pane.runner.total : "" : ""
            visible: !!text
            color: Style.accent
            font.pixelSize: 13; font.weight: Font.DemiBold
        }
        ListView {
            id: tasks
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true; spacing: 6
            model: pane.stats.items
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar {}
            Column {
                visible: !tasks.count
                anchors.centerIn: parent
                width: Math.min(290, parent.width - 16)
                spacing: 10
                Image { anchors.horizontalCenter: parent.horizontalCenter; source: Style.image("clock"); sourceSize: Qt.size(34,34) }
                LabelText {
                    text: "Очередь пуста"
                    width: parent.width; horizontalAlignment: Text.AlignHCenter; font.weight: Font.DemiBold
                }
                LabelText {
                    text: "Отметьте партии или запустите разбор всей выборки. Можно сделать паузу и продолжить после перезапуска."
                    wrapMode: Text.Wrap
                    width: parent.width; horizontalAlignment: Text.AlignHCenter
                    color: Style.secondary; font.pixelSize: 13; lineHeight: 1.18
                }
            }
            delegate: Rectangle {
                id: task
                required property var modelData
                readonly property bool active: modelData.state === "running"
                readonly property bool failed: modelData.state === "failed"
                readonly property bool done: modelData.state === "done"
                width: tasks.width - 7
                height: line.implicitHeight + 20
                color: active ? Style.hint : failed ? Style.peach : "#f4f7fa"
                radius: 9
                RowLayout {
                    id: line
                    anchors.centerIn: parent
                    width: parent.width - 18
                    ColumnLayout {
                        Layout.fillWidth: true; spacing: 4
                        LabelText {
                            Layout.fillWidth: true
                            text: task.modelData.site + " · " + task.modelData.title
                            font.weight: Font.DemiBold; font.pixelSize: 13
                        }
                        LabelText {
                            Layout.fillWidth: true
                            text: (task.active ? "Идёт разбор" : task.failed ? "Ошибка" : task.done ?
                                   task.modelData.detail || "Готово" : task.modelData.saved ?
                                   task.modelData.saved + " / " + task.modelData.total : "Ожидает") +
                                  "  ·  " + Style.count(task.modelData.budget.nodes) + " узл."
                            color: task.failed ? Style.warn : task.done || task.active ? Style.accent : Style.secondary
                            font.pixelSize: 12
                        }
                        LabelText {
                            Layout.fillWidth: true; visible: task.failed
                            text: task.modelData.detail; wrapMode: Text.Wrap
                            color: Style.warn; font.pixelSize: 12
                        }
                    }
                    ActionButton {
                        symbol: "next"; compact: true
                        tip: "Открыть партию"
                        onClicked: pane.desk.lab.openAt(task.modelData.gameId,0,0)
                    }
                    ActionButton {
                        visible: !task.active; compact: true
                        symbol: "close"; tip: "Убрать из очереди, сохранить отчёт"
                        onClicked: pane.queue.discard(task.modelData.id)
                    }
                }
            }
        }
        RowLayout {
            visible: pane.stats.total > 0
            Layout.fillWidth: true
            ActionButton {
                objectName: "queueRetry"
                compact: true; tone: "alert"
                visible: pane.stats.failed > 0
                text: "Повторить ошибки"
                tip: "Повторить только неудачные задания с выбранным движком и прежними лимитами"
                onClicked: pane.queue.retry()
            }
            Item { Layout.fillWidth: true }
            ActionButton {
                visible: pane.stats.done > 0
                compact: true; text: "Убрать готовые"
                tip: "Удалить готовые задания из списка, сохранить отчёты"
                onClicked: pane.queue.clearDone()
            }
        }
    }
}
