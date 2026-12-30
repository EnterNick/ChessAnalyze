pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

ColumnLayout {
    id: page
    required property var desk
    signal configure()
    signal loadFile()
    signal loadMonths()
    readonly property var lab: desk.lab
    readonly property var status: lab.status
    readonly property var games: lab.games
    readonly property bool wide: width >= 940
    readonly property bool planning: plan.visible
    property bool tasks: false
    property real savedY: 0

    function focusGame(index) {
        if (index < 0 || !gamesView.visible) return
        gamesView.forceLayout()
        gamesView.currentIndex = index
        gamesView.contentY = savedY
        gamesView.positionViewAtIndex(index, ListView.Contain)
        gamesView.forceActiveFocus(Qt.TabFocusReason)
    }
    function restore(id) {
        focusGame(games.findIndex(game => game.id === id))
    }
    function showSelection() {
        tasks = false
        const index = games.findIndex(game => game.selected)
        Qt.callLater(focusGame, Math.max(0, index))
    }
    function open(index) {
        if (!games[index]) return
        gamesView.currentIndex = index
        savedY = gamesView.contentY
        lab.openAt(games[index].id, 0, 0)
    }
    spacing: 10

    QueuePopup {
        id: plan
        parent: Overlay.overlay
        desk: page.desk
        onConfigure: page.configure()
        onStarted: page.tasks = true
    }
    TabPair {
        objectName: "queueTabs"
        visible: !page.wide
        Layout.fillWidth: true
        firstLabel: "Партии"
        secondLabel: "Очередь  ·  " + page.desk.queue.state.remaining
        second: page.tasks
        onSelected: second => page.tasks = second
    }
    RowLayout {
        Layout.fillWidth: true
        Layout.fillHeight: true
        spacing: 15
        Rectangle {
            id: table
            visible: page.wide || !page.tasks
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumWidth: 350
            radius: 14; color: Style.paper
            readonly property bool narrow: width < 650
            ColumnLayout {
                anchors.fill: parent
                anchors.margins: table.narrow ? 11 : 17
                spacing: 10
                RowLayout {
                    Layout.fillWidth: true
                    LabelText {
                        Layout.fillWidth: true
                        text: "Партии  ·  " + page.status.matches
                        font.weight: Font.Bold
                        font.pixelSize: table.narrow ? 16 : 19
                    }
                    ActionButton {
                        objectName: "addFile"
                        text: "PGN"; symbol: "folder"; tone: "outline"
                        compact: true; tip: "Импортировать одну или несколько партий"
                        onClicked: page.loadFile()
                    }
                    ActionButton {
                        objectName: "addMonths"
                        text: "За период"; symbol: "download"; tone: "outline"
                        compact: true; tip: "Загрузить или обновить период"
                        onClicked: page.loadMonths()
                    }
                }
                RowLayout {
                    Layout.fillWidth: true
                    CheckBox {
                        id: select
                        objectName: "selectAll"
                        enabled: page.status.matches > 0
                        checked: enabled && page.status.selected === page.status.matches
                        text: page.status.selected ? "Выбрано " + page.status.selected : "Все"
                        font.pixelSize: 13
                        onClicked: page.lab.selectAll(checked)
                    }
                    Item { Layout.fillWidth: true }
                    ActionButton {
                        objectName: "batchPlan"
                        text: (page.status.selected ? "Разобрать отмеченные" : "Разобрать всю выборку") + "  ·  " + (page.status.selected || page.status.matches)
                        tone: "primary"; symbol: "play"
                        compact: table.narrow
                        enabled: page.status.matches > 0 && !page.status.busy
                        tip: page.status.selected ? "Настроить разбор отмеченных партий" : "Разобрать все отфильтрованные партии"
                        onClicked: plan.open()
                    }
                }
                LabelText {
                    visible: page.status.personal < page.status.matches
                    Layout.fillWidth: true
                    color: Style.secondary; wrapMode: Text.Wrap
                    text: "Для личной статистики выберите игрока. В PGN можно указать свою сторону вручную."
                    font.pixelSize: 12
                }
                Rectangle { Layout.fillWidth: true; height: 1; color: Style.line }
                ListView {
                    id: gamesView
                    objectName: "catalogGames"
                    activeFocusOnTab: true
                    highlightMoveDuration: 0
                    Keys.onReturnPressed: page.open(currentIndex)
                    Keys.onEnterPressed: page.open(currentIndex)
                    Layout.fillWidth: true; Layout.fillHeight: true
                    clip: true
                    spacing: 4
                    boundsBehavior: Flickable.StopAtBounds
                    model: page.games.length
                    ScrollBar.vertical: ScrollBar {}
                    Column {
                        anchors.centerIn: parent
                        width: Math.min(350, parent.width - 22)
                        visible: !gamesView.count
                        spacing: 8
                        LabelText {
                            width: parent.width; horizontalAlignment: Text.AlignHCenter
                            font.pixelSize: 17; font.weight: Font.DemiBold
                            text: page.status.total ? "Ничего не найдено" : "Добавьте первую партию"
                        }
                        LabelText {
                            width: parent.width; horizontalAlignment: Text.AlignHCenter
                            font.pixelSize: 13; color: Style.secondary
                            wrapMode: Text.Wrap; lineHeight: 1.2
                            text: page.status.total ? "Измените игрока или сбросьте фильтры." :
                                "Откройте PGN или загрузите партии с Chess.com или Lichess. Демопартия не входит в статистику."
                        }
                    }
                    delegate: Rectangle {
                        id: item
                        required property int index
                        readonly property var game: page.games[index] || ({})
                        width: gamesView.width - 8
                        height: table.narrow ? 82 : 71
                        radius: 9
                        border.width: gamesView.currentIndex === index && gamesView.activeFocus ? 2 : 1
                        border.color: gamesView.currentIndex === index && (gamesView.activeFocus || game.id === page.lab.origin.gameId) ? Style.focus : "transparent"
                        color: game.selected ? Style.hint : mouse.containsMouse ? "#e9f1f5" : index % 2 ? "#f5f8fb" : "white"
                        MouseArea {
                            id: mouse
                            objectName: "catalogGame_" + item.index
                            anchors.fill: parent; cursorShape: Qt.PointingHandCursor
                            hoverEnabled: true
                            onClicked: page.open(item.index)
                        }
                        RowLayout {
                            anchors.fill: parent
                            anchors.leftMargin: 1; anchors.rightMargin: 8
                            spacing: table.narrow ? 4 : 12
                            CheckBox {
                                objectName: "catalogCheck_" + item.index
                                checked: !!item.game.selected
                                Accessible.name: "Отметить " + item.game.title
                                onClicked: page.lab.toggle(item.game.id)
                            }
                            ColumnLayout {
                                Layout.fillWidth: true
                                spacing: 3
                                LabelText {
                                    Layout.fillWidth: true
                                    text: item.game.title || ""
                                    font.pixelSize: table.narrow ? 13 : 14
                                    font.weight: Font.DemiBold
                                }
                                LabelText {
                                    Layout.fillWidth: true
                                    text: [item.game.site, item.game.date, item.game.time, table.narrow ? "" : item.game.category,
                                           table.narrow ? "" : item.game.opening].filter(x => x).join("  ·  ")
                                    font.pixelSize: 12; color: Style.secondary
                                }
                                LabelText {
                                    Layout.fillWidth: true
                                    visible: table.narrow && !!item.game.opening
                                    text: item.game.opening || ""
                                    font.pixelSize: 12; color: Style.secondary
                                }
                            }
                            Choice {
                                visible: !!item.game.local
                                objectName: "chooseSide_" + item.index
                                Layout.preferredWidth: table.narrow ? 91 : 110
                                implicitHeight: 32
                                model: ["Авто", "Белые", "Чёрные"]
                                displayText: item.game.color || "Сторона"
                                currentIndex: ["","w","b"].indexOf(item.game.side)
                                onActivated: i => page.lab.assign(item.game.id, ["","w","b"][i])
                            }
                            LabelText {
                                visible: !item.game.local && !!item.game.color
                                text: item.game.color || ""
                                font.pixelSize: 12; color: Style.secondary
                            }
                            ColumnLayout {
                                Layout.preferredWidth: table.narrow ? 54 : 86
                                spacing: 3
                                LabelText {
                                    Layout.fillWidth: true
                                    horizontalAlignment: Text.AlignRight
                                    text: item.game.score || ""
                                    color: item.game.result === "Победа" ? Style.accent :
                                           item.game.result === "Поражение" ? Style.warn : Style.ink
                                    font.weight: Font.Bold
                                }
                                LabelText {
                                    Layout.fillWidth: true; horizontalAlignment: Text.AlignRight
                                    text: item.game.reviewed ? "Готово" : item.game.plies ? item.game.plies + " п/х" : "—"
                                    font.pixelSize: 12
                                    color: item.game.reviewed ? Style.accent : Style.secondary
                                }
                            }
                            ActionButton {
                                visible: !table.narrow
                                compact: true; symbol: "next"; tip: "Открыть партию"
                                onClicked: page.open(item.index)
                            }
                        }
                    }
                }
            }
        }
        QueuePane {
            visible: page.wide || page.tasks
            Layout.preferredWidth: page.wide ? Math.max(344, Math.min(430, page.width * 0.32)) : page.width
            Layout.fillWidth: !page.wide
            Layout.fillHeight: true
            desk: page.desk
        }
    }
}
