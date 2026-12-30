pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

Rectangle {
    id: panel
    required property var desk
    required property bool overlay
    signal dismiss()
    signal importPgn()
    signal chooseRange()
    signal pastePgn()
    signal showProfile()
    signal saveMonth()
    signal removeRequested(int gameId, string name)

    readonly property bool compact: height < 540
    readonly property var shelf: desk.shelf
    readonly property var sourceState: shelf.state
    readonly property bool lichess: sourceState.site === "lichess"
    readonly property var months: sourceState.months
    readonly property string year: sourceState.month.slice(0,4)
    readonly property var years: months.map(m => m.slice(0,4)).filter((v,i,a) => a.indexOf(v) === i)
    readonly property var byYear: months.filter(m => m.slice(0,4) === year)
    readonly property var names: ["Январь","Февраль","Март","Апрель","Май","Июнь",
                                  "Июль","Август","Сентябрь","Октябрь","Ноябрь","Декабрь"]
    property int colorIndex: 0
    property int timeIndex: 0
    readonly property var controls: ["Все контроли", "Пуля", "Блиц", "Рапид", "Заочные", "Ультрапуля", "Классика"]
    readonly property var filtered: shelf.games.filter(game => {
        if (colorIndex && game.side !== (colorIndex === 1 ? "w" : "b")) return false
        if (timeIndex && game.category !== controls[timeIndex]) return false
        const term = filter.text.trim().toLowerCase()
        return !term || (game.white + " " + game.black).toLowerCase().includes(term)
    })
    readonly property bool empty: !sourceState.busy && !shelf.games.length && !sourceState.error &&
                                 !sourceState.notice && (sourceState.local || !sourceState.month)
    color: "white"

    function resetFilters() {
        colorIndex = 0
        timeIndex = 0
        filter.text = ""
        games.positionViewAtBeginning()
    }
    function fromWelcome(site, name) {
        shelf.selectSite(site)
        nick.text = name
        submit()
    }
    function submit() {
        if (sourceState.busy) return
        resetFilters()
        panel.forceActiveFocus()
        shelf.search(nick.text)
        if (!lichess && shelf.state.name && !shelf.state.error) desk.lab.suggest(shelf.state.account)
    }
    function openRow(game) {
        let id = game.id
        let owner = game.owner
        let identity = owner
        const ply = sourceState.single ? sourceState.linkPly : 0
        if (sourceState.preview) {
            const side = sideChoice.currentIndex === 1 ? "b" : "w"
            if (sourceState.single) {
                owner = side === "b" ? game.black : game.white
                identity = side === "b" ? game.blackId : game.whiteId
            }
            id = shelf.saveResult(game.previewIndex, side)
            if (!id) return
        }
        if (desk.openGame(id, owner)) {
            if (ply && ply <= desk.game.length) desk.select(ply)
            if (lichess && identity) desk.lab.suggest("lichess:" + identity.toLowerCase())
            panel.dismiss()
        }
    }
    Connections {
        target: panel.shelf
        function onGamesChanged() {
            const state = panel.shelf.state
            if (state.single) {
                sideChoice.currentIndex = state.linkSide === "b" ? 1 : 0
                nick.text = "https://lichess.org/" + state.linkId
            } else if (!nick.activeFocus && !state.linkId) nick.text = state.name
            if (panel.activeFocus) Qt.callLater(panel.focusResults)
        }
    }
    function focusResults() {
        if (!panel.visible || sourceState.busy || !games.count) return
        games.currentIndex = 0
        games.positionViewAtBeginning()
        games.forceActiveFocus(Qt.TabFocusReason)
    }
    function focusSearch() {
        if (sourceState.local) shelf.showLocal(false)
        nick.forceActiveFocus()
        nick.selectAll()
    }

    Rectangle { width: 1; height: parent.height; anchors.right: parent.right; color: Style.line }
    ColumnLayout {
        anchors.fill: parent
        anchors.leftMargin: 17; anchors.rightMargin: 17
        anchors.topMargin: panel.compact ? 7 : 16
        anchors.bottomMargin: panel.compact ? 7 : 13
        spacing: panel.compact ? 5 : 10
        RowLayout {
            visible: !panel.compact
            Layout.fillWidth: true
            LabelText {
                Layout.fillWidth: true
                text: "Партии"
                font.weight: Font.Bold
                font.pixelSize: 22
            }
            ActionButton {
                visible: panel.overlay
                symbol: "close"
                compact: true
                tip: "Скрыть панель"
                onClicked: panel.dismiss()
            }
        }
        RowLayout {
            Layout.fillWidth: true
            SourceTabs {
                objectName: "sourceTabs"
                Layout.fillWidth: true
                site: panel.sourceState.site
                onSelected: key => {
                    panel.resetFilters()
                    panel.shelf.selectSite(key)
                    nick.text = panel.shelf.state.name
                    if (key !== "local") nick.forceActiveFocus()
                }
            }
            ActionButton {
                visible: panel.overlay && panel.compact
                symbol: "close"
                compact: true
                tip: "Скрыть панель"
                onClicked: panel.dismiss()
            }
        }
        RowLayout {
            Layout.fillWidth: true
            visible: !panel.sourceState.local
            spacing: 6
            Field {
                id: nick
                objectName: "nickname"
                Layout.fillWidth: true
                Layout.minimumWidth: 50
                implicitWidth: 120
                text: panel.sourceState.name
                enabled: !panel.sourceState.busy
                placeholderText: panel.lichess ? "Ник или ссылка" : "Ник на Chess.com"
                Accessible.name: placeholderText
                maximumLength: 512
                onAccepted: panel.submit()
                Keys.onDownPressed: panel.focusResults()
                Keys.onEscapePressed: panel.forceActiveFocus()
            }
            ActionButton {
                objectName: "search"
                symbol: panel.sourceState.busy ? "stop" : "search"
                tone: panel.sourceState.busy ? "alert" : "primary"
                text: panel.sourceState.busy ? "Стоп" : "Найти"
                tip: panel.sourceState.busy ? "Остановить загрузку" : "Найти партии (Enter)"
                onClicked: panel.sourceState.busy ? panel.shelf.cancel() : panel.submit()
            }
        }
        Field {
            id: filter
            objectName: "filter"
            Layout.fillWidth: true
            placeholderText: panel.sourceState.local ? "Поиск по игроку" : "Найти соперника"
            Accessible.name: placeholderText
            onAccepted: panel.focusResults()
            Keys.onDownPressed: panel.focusResults()
            visible: panel.shelf.games.length > 0 && !panel.sourceState.single &&
                     (panel.sourceState.local || panel.lichess || panel.height >= 615 || !!text)
            Keys.onEscapePressed: panel.forceActiveFocus()
        }
        RowLayout {
            Layout.fillWidth: true
            visible: !panel.sourceState.local && panel.sourceState.players.length > 0 &&
                     !panel.sourceState.single && (!panel.lichess || !panel.compact)
            LabelText { text: "Архив"; font.pixelSize: 13; color: Style.secondary }
            Choice {
                id: players
                objectName: "players"
                Layout.fillWidth: true
                model: panel.sourceState.players
                currentIndex: model.indexOf(panel.sourceState.name)
                displayText: currentIndex < 0 ? "Недавние игроки" : currentText
                enabled: !panel.sourceState.busy
                onActivated: i => {
                    nick.text = model[i]
                    panel.submit()
                }
            }
            ActionButton {
                objectName: "profileOpen"
                visible: !panel.lichess
                compact: true
                enabled: !panel.sourceState.busy && !!panel.sourceState.name
                symbol: "person"
                tone: "outline"
                tip: "Открыть профиль " + panel.sourceState.name
                onClicked: panel.showProfile()
            }
        }
        RowLayout {
            Layout.fillWidth: true
            visible: panel.lichess && !panel.sourceState.single
            enabled: !panel.sourceState.busy
            spacing: 5
            Choice {
                objectName: "lichessMonths"
                visible: panel.months.length > 0
                Layout.fillWidth: true
                Layout.minimumWidth: 87
                implicitWidth: 100
                model: ["Недавние"].concat(panel.months)
                currentIndex: panel.sourceState.preview ? 0 : panel.months.indexOf(panel.sourceState.month) + 1
                Accessible.name: "Сохранённые месяцы Lichess"
                onActivated: i => {
                    panel.resetFilters()
                    if (i === 0) panel.shelf.refresh()
                    else panel.shelf.selectMonth(panel.months[i-1])
                }
            }
            ActionButton {
                objectName: "lichessRange"
                Layout.fillWidth: !panel.months.length
                tone: "outline"
                compact: true
                text: "За период"
                symbol: "download"
                onClicked: {
                    const input = nick.text.trim()
                    if (input && (!input.includes("/") || input.startsWith("https://lichess.org/@/")))
                        panel.shelf.lookupMonths(input)
                    panel.chooseRange()
                }
            }
            ActionButton {
                visible: !!panel.sourceState.name
                compact: true
                symbol: "refresh"
                tone: "outline"
                tip: "Загрузить недавние партии"
                onClicked: panel.shelf.refresh()
            }
        }
        Choice {
            id: sideChoice
            objectName: "linkSide"
            Layout.fillWidth: true
            visible: panel.sourceState.single
            Accessible.name: "Открыть партию со стороны игрока"
            readonly property var game: panel.shelf.games[0] || ({})
            model: ["За белых  ·  " + (game.white || ""), "За чёрных  ·  " + (game.black || "")]
        }
        RowLayout {
            Layout.fillWidth: true
            visible: !panel.sourceState.local && !panel.lichess && panel.months.length > 0
            enabled: !panel.sourceState.busy
            spacing: 6
            Choice {
                objectName: "year"
                Layout.preferredWidth: 83
                model: panel.years
                currentIndex: panel.years.indexOf(panel.year)
                onActivated: i => {
                    panel.resetFilters()
                    panel.shelf.selectMonth(panel.months.find(m => m.startsWith(panel.years[i] + "/")))
                }
            }
            Choice {
                objectName: "month"
                Layout.fillWidth: true
                model: panel.byYear.map(m => panel.names[Number(m.slice(5))-1])
                currentIndex: panel.byYear.indexOf(panel.sourceState.month)
                onActivated: i => {
                    panel.resetFilters()
                    panel.shelf.selectMonth(panel.byYear[i])
                }
            }
            ActionButton {
                compact: true
                objectName: "loadRange"
                tone: "outline"
                symbol: "download"
                tip: "Загрузить несколько месяцев"
                onClicked: panel.chooseRange()
            }
            ActionButton {
                compact: true
                objectName: "refresh"
                symbol: "refresh"
                tone: "outline"
                tip: "Обновить месяцы и текущий архив"
                onClicked: panel.shelf.refresh()
            }
        }
        RowLayout {
            visible: panel.shelf.games.length > 0 && !panel.sourceState.single
            Layout.fillWidth: true
            spacing: 6
            Choice {
                objectName: "sideFilter"
                Layout.fillWidth: true
                Layout.preferredWidth: 114
                model: ["Оба цвета", "Белые", "Чёрные"]
                currentIndex: panel.colorIndex
                onActivated: index => panel.colorIndex = index
            }
            Choice {
                objectName: "controlFilter"
                Layout.fillWidth: true
                Layout.preferredWidth: 146
                model: panel.controls
                currentIndex: panel.timeIndex
                onActivated: index => panel.timeIndex = index
            }
        }
        LabelText {
            visible: panel.sourceState.busy || (!panel.sourceState.local && !!text)
            text: panel.sourceState.profiling ? "Загрузка профиля…" :
                  panel.sourceState.busy ? "Загрузка архива…" : panel.sourceState.error || panel.sourceState.notice
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            maximumLineCount: 4
            font.pixelSize: 13
            color: panel.sourceState.error ? Style.warn : Style.secondary
        }
        RowLayout {
            visible: !!panel.shelf.games.length && (!panel.compact || (!panel.sourceState.busy && !panel.sourceState.error))
            Layout.fillWidth: true
            LabelText {
                text: panel.sourceState.single ? (panel.sourceState.linkPly ? "Открыть на полуходе " + panel.sourceState.linkPly : "Нажмите на партию для разбора") :
                      (panel.sourceState.local ? "На устройстве · " : panel.sourceState.preview ?
                          "Недавние · " : panel.lichess ? "Сохранено · " : "В этом месяце · ") + panel.filtered.length
                Layout.fillWidth: true
                color: Style.secondary
                font.pixelSize: 12
                font.weight: Font.DemiBold
            }
            ActionButton {
                compact: true
                visible: panel.timeIndex > 0 || panel.colorIndex > 0 || filter.text.length > 0
                text: "Сбросить"
                onClicked: panel.resetFilters()
            }
            ActionButton {
                objectName: "saveMonth"
                visible: !panel.sourceState.local && !panel.sourceState.preview
                compact: true
                symbol: "download"
                tip: "Весь сохранённый месяц в PGN · " + panel.shelf.games.length + " партий"
                onClicked: panel.saveMonth()
            }
        }

        Item {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: 0
            clip: true
            Column {
                anchors.centerIn: parent
                width: parent.width - 14
                spacing: 12
                visible: panel.empty
                Image {
                    visible: parent.parent.height > 260
                    width: 157; height: 126
                    anchors.horizontalCenter: parent.horizontalCenter
                    source: Style.image("find")
                    sourceSize: Qt.size(314,252)
                }
                LabelText {
                    text: panel.sourceState.local ? "Пока нет партий" : "Найдите свои партии"
                    font.pixelSize: 17
                    font.weight: Font.DemiBold
                    horizontalAlignment: Text.AlignHCenter
                    width: parent.width
                }
                LabelText {
                    width: parent.width
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.WordWrap
                    lineHeight: 1.25
                    font.pixelSize: 13
                    color: Style.secondary
                    text: panel.sourceState.local
                        ? "Импортируйте PGN или загрузите архив по нику. Партии и отчёты будут доступны без интернета."
                        : panel.lichess ? "Введите ник, чтобы увидеть последние партии, или вставьте ссылку Lichess. Выбранная партия сохранится при открытии."
                        : "Введите ник игрока на Chess.com и выберите месяц. Вход в аккаунт не нужен."
                }
            }
            LabelText {
                anchors.centerIn: parent
                width: parent.width
                horizontalAlignment: Text.AlignHCenter
                visible: !!panel.shelf.games.length && !panel.filtered.length
                text: "Нет партий по этим фильтрам"
                color: Style.secondary
            }
            ListView {
                id: games
                property int selectedId: panel.desk.game.id
                function showSelected() {
                    const idx = panel.filtered.findIndex(game => game.id === selectedId)
                    if (idx >= 0) positionViewAtIndex(idx, ListView.Contain)
                }
                onSelectedIdChanged: Qt.callLater(showSelected)
                onModelChanged: Qt.callLater(showSelected)
                Component.onCompleted: Qt.callLater(showSelected)
                onHeightChanged: Qt.callLater(showSelected)
                objectName: "games"
                activeFocusOnTab: true
                function openCurrent() {
                    if (currentIndex >= 0 && currentIndex < count) panel.openRow(model[currentIndex])
                }
                Keys.onReturnPressed: openCurrent()
                Keys.onEnterPressed: openCurrent()
                anchors.fill: parent
                spacing: 3
                model: panel.filtered
                boundsBehavior: Flickable.StopAtBounds
                clip: true
                ScrollBar.vertical: ScrollBar { width: 5 }
                delegate: ItemDelegate {
                    id: game
                    required property var modelData
                    readonly property bool current: modelData.id === panel.desk.game.id
                    readonly property bool won: (modelData.side === "w" && modelData.score === "1–0")
                                              || (modelData.side === "b" && modelData.score === "0–1")
                    objectName: "game_" + modelData.id
                    width: games.width - 6
                    height: 65
                    padding: 9
                    Accessible.name: modelData.white + " — " + modelData.black + " " + modelData.score
                    onClicked: panel.openRow(modelData)
                    background: Rectangle {
                        radius: 9
                        color: game.current ? Style.hint : game.hovered ? Style.mist : "white"
                        border.width: game.visualFocus || (games.activeFocus && game.ListView.isCurrentItem) ? 2 : 0
                        border.color: Style.focus
                    }
                    contentItem: ColumnLayout {
                        spacing: 4
                        RowLayout {
                            spacing: 7
                            Rectangle {
                                visible: !!game.modelData.side
                                radius: 7; implicitWidth: 13; implicitHeight: 13
                                color: game.modelData.side === "w" ? "white" : Style.ink
                                border.width: game.modelData.side === "w" ? 1 : 0
                                border.color: "#8197ac"
                            }
                            LabelText {
                                Layout.fillWidth: true
                                text: game.modelData.name
                                font.weight: Font.DemiBold
                                color: game.current ? Style.accent : Style.ink
                            }
                            Image {
                                visible: game.modelData.reviewed
                                Layout.preferredWidth: 15; Layout.preferredHeight: 15
                                source: Style.image("chart")
                            }
                            LabelText {
                                text: game.modelData.score
                                color: game.won ? Style.accent : Style.ink
                                font.weight: Font.DemiBold
                            }
                        }
                        RowLayout {
                            LabelText {
                                Layout.fillWidth: true
                                color: Style.secondary
                                font.pixelSize: 12
                                text: [panel.sourceState.local ? game.modelData.site : "",
                                       game.modelData.category, game.modelData.time].filter(x => x && x !== "—").join("  ") || "PGN"
                            }
                            LabelText {
                                text: game.modelData.date
                                font.pixelSize: 12
                                color: Style.secondary
                            }
                        }
                    }
                    ToolTip.visible: hovered && !deleteButton.hovered
                    ToolTip.delay: 700
                    ToolTip.text: (game.modelData.white + " — " + game.modelData.black + "  " +
                                   game.modelData.fullDate).replace(/</g,"‹").replace(/>/g,"›")
                    HoverHandler { cursorShape: Qt.PointingHandCursor }
                    ActionButton {
                        id: deleteButton
                        objectName: "remove_" + game.modelData.id
                        anchors.right: parent.right
                        anchors.rightMargin: 2
                        anchors.bottom: parent.bottom
                        anchors.bottomMargin: 1
                        symbol: "trash"
                        tip: "Удалить с устройства"
                        tone: "outline"
                        compact: true
                        height: 28
                        visible: !panel.sourceState.preview && (game.hovered || hovered || visualFocus) && !panel.sourceState.busy
                        enabled: !panel.sourceState.busy
                        onClicked: panel.removeRequested(game.modelData.id, game.modelData.white + " — " + game.modelData.black)
                    }
                }
            }
        }
        LabelText {
            visible: !panel.compact && !panel.sourceState.local && !!panel.sourceState.checked
            Layout.fillWidth: true
            color: Style.secondary
            text: "Обновлено " + panel.sourceState.checked
            font.pixelSize: 12
        }
        Rectangle { Layout.fillWidth: true; color: Style.line; height: 1 }
        RowLayout {
            Layout.fillWidth: true
            spacing: 6
            ActionButton {
                objectName: "openFile"
                Layout.fillWidth: true
                tone: "outline"
                symbol: "folder"
                text: "Открыть PGN"
                tip: "Открыть файл (Ctrl+O)"
                onClicked: panel.importPgn()
            }
            ActionButton {
                symbol: "paste"
                objectName: "paste"
                tone: "outline"
                tip: "Вставить текст PGN"
                onClicked: panel.pastePgn()
            }
        }
    }
}
