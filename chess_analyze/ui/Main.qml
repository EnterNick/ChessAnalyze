pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Templates as T
import QtQuick.Layouts
import QtQuick.Dialogs as Files

ApplicationWindow {
    id: host
    required property var desk
    objectName: "mainWindow"
    title: "ChessAnalyze"
    visible: true
    width: Math.min(desk.windowSize.width || 1440, Math.max(minimumWidth, Screen.desktopAvailableWidth - (desk.windowSize.width ? 4 : 68)))
    height: Math.min(desk.windowSize.height || 944, Math.max(minimumHeight, Screen.desktopAvailableHeight - (desk.windowSize.height ? 38 : 80)))
    minimumWidth: 450
    minimumHeight: 475
    color: Style.mist
    font.family: Style.family
    font.pixelSize: 14
    palette.highlight: Style.accent
    palette.highlightedText: "white"
    palette.text: Style.ink
    palette.buttonText: Style.ink
    palette.button: Style.mist
    palette.base: "white"
    palette.window: "white"
    palette.windowText: Style.ink
    readonly property var game: desk.game
    readonly property bool wide: width >= 1190
    readonly property real railWidth: Math.min(340, Math.max(302, width * 0.225))
    property int page: 0
    readonly property bool reviewing: page === 0
    property bool pinned: true
    property bool flyout: false
    readonly property bool browsing: reviewing && (wide ? pinned : flyout)
    readonly property bool typing: activeFocusItem instanceof TextInput || activeFocusItem instanceof TextEdit ||
                                   activeFocusItem instanceof ComboBox
    readonly property bool dialogOpen: welcome.visible || libraries.visible || updates.visible ||
                                      markConfirmation.visible || unsavedDialog.visible ||
                                      moveEntry.visible || range.visible || importPreview.visible ||
                                      settings.visible || confirm.visible || paste.visible || actions.visible ||
                                      help.visible || losses.visible || gradeDetails.visible || gradeSummary.visible ||
                                      profile.visible || workspace.promoting ||
                                      dataSpace.dialogOpen || pgnFile.visible || exportFile.visible
    readonly property bool freeKeys: reviewing && !dialogOpen && !typing && !flyout
    readonly property var updateState: desk.updates.state
    onDialogOpenChanged: {
        if (dialogOpen) replayTimer.stop()
        desk.updates.blockRestart(dialogOpen)
    }
    Component.onCompleted: {
        if (desk.welcome) welcome.open()
    }
    onWideChanged: flyout = false
    property bool discardChanges: false
    onClosing: event => {
        if (!discardChanges && !desk.retrySave()) {
            event.accepted = false
            unsavedDialog.open()
            return
        }
        if (visibility === Window.Windowed) desk.saveSize(width, height)
    }

    // Only keyboard traversal should scroll the viewport. Walk from the
    // innermost move strip to its enclosing panel before revealing the panel.
    function showKeyboardFocus() {
        const control = activeFocusItem as T.Control
        if (!control || !control.visualFocus) return
        let ancestor = control.parent
        while (ancestor) {
            const scroll = ancestor as Flickable
            if (scroll && scroll.visible && scroll.objectName !== "exampleList") {
                const rect = control.mapToItem(scroll, 0, 0, control.width, control.height)
                if (scroll.contentHeight > scroll.height && rect.height < scroll.height) {
                    const dy = Math.min(0, rect.y - 3) + Math.max(0, rect.y + rect.height + 3 - scroll.height)
                    if (dy) scroll.contentY = Math.max(scroll.originY, Math.min(
                        scroll.originY + scroll.contentHeight - scroll.height, scroll.contentY + dy))
                }
                if (scroll.contentWidth > scroll.width && rect.width < scroll.width) {
                    const dx = Math.min(0, rect.x - 3) + Math.max(0, rect.x + rect.width + 3 - scroll.width)
                    if (dx) scroll.contentX = Math.max(scroll.originX, Math.min(
                        scroll.originX + scroll.contentWidth - scroll.width, scroll.contentX + dx))
                }
            }
            ancestor = ancestor.parent
        }
    }
    onActiveFocusItemChanged: Qt.callLater(showKeyboardFocus)

    function navigate(index) {
        replayTimer.stop()
        flyout = false
        const restoring = reviewing && index && desk.lab.origin.page === index
        page = index
        desk.lab.visit(index)
        if (index === 0) workspace.forceActiveFocus()
        else if (restoring) Qt.callLater(dataSpace.restore)
        else dataSpace.forceActiveFocus()
    }
    function browse(visible) {
        if (visible && !reviewing) navigate(0)
        if (wide) pinned = visible
        else flyout = visible
        if (!visible) workspace.forceActiveFocus()
    }
    function notify(message, error) {
        toast.message = message
        toast.error = error
        toast.open()
        toastTimer.restart()
    }
    function configure() {
        replayTimer.stop()
        settings.open()
    }
    function removeGame(gameId, title) {
        confirm.gameId = gameId
        confirm.name = title
        confirm.open()
    }

    Timer {
        id: replayTimer
        interval: 1150
        repeat: true
        property bool stepping: false
        property int ply: host.desk.position.ply
        property int branch: host.desk.position.branch
        property bool reply: host.desk.position.responding
        onReplyChanged: if (!stepping) stop()
        property int node: host.desk.study.index
        property int lineStep: host.desk.position.step
        onLineStepChanged: if (!stepping) stop()
        onNodeChanged: if (!stepping) stop()
        onPlyChanged: if (!stepping) stop()
        onBranchChanged: if (!stepping) stop()
        function toggle() {
            if (running) { stop(); return }
            if (host.desk.position.atEnd) {
                host.desk.seek(false)
            }
            start()
        }
        onTriggered: {
            stepping = true
            if (!host.desk.position.atEnd) host.desk.step(1)
            stepping = false
            if (host.desk.position.atEnd) stop()
        }
    }

    Connections {
        target: host.desk
        function onOpened() { replayTimer.stop() }
        function onConfirmMark(move) { markConfirmation.move = move; Qt.callLater(markConfirmation.open) }
        function onNotice(message, error) { host.notify(message, error) }
    }
    Connections {
        target: host.desk.lab
        function onOpened() { host.navigate(0); workspace.contentY = 0 }
        function onReturnToExamples(index) {
            host.navigate(2)
            Qt.callLater(dataSpace.restoreDeleted, index)
        }
    }
    Connections {
        target: host.desk.importer
        function onReady() { importPreview.open() }
        function onCommitted() { if (host.page !== 1) host.navigate(0) }
    }
    Shortcut { sequence: "F11"; onActivated: host.visibility === Window.FullScreen ? host.showNormal() : host.showFullScreen() }
    Shortcut {
        sequence: "Alt+Left"
        enabled: host.freeKeys && routeBar.visible
        onActivated: host.navigate(routeBar.origin.page)
    }
    Shortcut {
        sequence: "Alt+Up"
        enabled: host.freeKeys && routeBar.origin.previous
        onActivated: host.desk.lab.adjacent(-1)
    }
    Shortcut {
        sequence: "Alt+Down"
        enabled: host.freeKeys && routeBar.origin.next
        onActivated: host.desk.lab.adjacent(1)
    }
    Shortcut { sequence: "Ctrl+1"; enabled: !host.dialogOpen; onActivated: host.navigate(0) }
    Shortcut { sequence: "Ctrl+2"; enabled: !host.dialogOpen; onActivated: host.navigate(1) }
    Shortcut { sequence: "Ctrl+3"; enabled: !host.dialogOpen; onActivated: host.navigate(2) }
    Shortcut { sequence: "Ctrl+4"; enabled: !host.dialogOpen; onActivated: host.navigate(3) }
    Shortcut {
        sequence: "Ctrl+L"
        enabled: !host.dialogOpen
        onActivated: {
            host.browse(true)
            replayTimer.stop()
            panel.focusSearch()
        }
    }
    Shortcut { sequence: "Ctrl+M"; enabled: host.freeKeys; onActivated: { replayTimer.stop(); moveEntry.open() } }
    Shortcut { sequence: "Ctrl+Z"; enabled: host.freeKeys && host.desk.position.study; onActivated: host.desk.step(-1) }
    Shortcut { sequence: "Ctrl+Shift+Z"; enabled: host.freeKeys && host.desk.position.study; onActivated: host.desk.step(1) }
    Shortcut { sequence: "Ctrl+B"; enabled: host.freeKeys; onActivated: host.desk.bookmark() }
    Shortcut { sequence: "V"; enabled: host.freeKeys; onActivated: host.desk.startStudy(false) }
    Shortcut { sequence: "Ctrl+Q"; onActivated: host.close() }
    Shortcut { sequences: [StandardKey.Open]; enabled: !host.typing && !host.dialogOpen; onActivated: pgnFile.open() }
    Shortcut { sequence: "Left"; enabled: host.freeKeys; onActivated: { replayTimer.stop(); host.desk.step(-1) } }
    Shortcut { sequence: "Right"; enabled: host.freeKeys; onActivated: { replayTimer.stop(); host.desk.step(1) } }
    Shortcut { sequence: "Space"; enabled: host.freeKeys &&
        !(host.activeFocusItem instanceof T.AbstractButton && (host.activeFocusItem as T.AbstractButton).visualFocus); onActivated: replayTimer.toggle() }
    Shortcut { sequence: "F"; enabled: host.freeKeys; onActivated: host.desk.flip() }
    Shortcut {
        sequence: "Home"; enabled: host.freeKeys
        onActivated: { replayTimer.stop(); host.desk.seek(false) }
    }
    Shortcut {
        sequence: "End"; enabled: host.freeKeys
        onActivated: {
            replayTimer.stop()
            host.desk.seek(true)
        }
    }
    Shortcut {
        sequence: "Escape"
        enabled: host.freeKeys || (host.flyout && !host.dialogOpen) ||
                 (host.reviewing && !host.dialogOpen && host.activeFocusItem instanceof ComboBox &&
                  !(host.activeFocusItem as ComboBox).popup.visible)
        onActivated: {
            replayTimer.stop()
            if (host.flyout) host.browse(false)
            else if (workspace.selectedPiece) workspace.clearInput()
            else if (workspace.confirmingCut) workspace.confirmingCut = false
            else if (host.desk.position.preview) {
                host.desk.endStudy()
                workspace.contentY = 0
                workspace.forceActiveFocus()
            }
        }
    }

    header: Rectangle {
        height: host.width < 720 ? 54 : 62
        color: Style.paper
        Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: Style.line }
        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: host.width < 720 ? 12 : 20
            anchors.rightMargin: host.width < 720 ? 12 : 17
            spacing: 9
            Image { source: Style.image("logo"); sourceSize: Qt.size(92,92); Layout.preferredHeight: 35; Layout.preferredWidth: 35 }
            LabelText {
                text: "ChessAnalyze"
                visible: host.width > 700
                font.pixelSize: 19
                font.weight: Font.Bold
                font.letterSpacing: -0.5
            }
            Item { Layout.preferredWidth: host.railWidth - 249; visible: host.wide && host.reviewing }
            ActionButton {
                objectName: "libraryToggle"
                symbol: "archive"
                tip: "Показать или скрыть партии (Ctrl+L)"
                text: host.width < 1050 || (host.wide && host.pinned) ? "" : "Партии"
                tone: host.browsing ? "accent" : "outline"
                compact: true
                onClicked: host.browse(!host.browsing)
            }
            PageTabs {
                current: host.page
                remaining: host.desk.queue.state.remaining
                collapsed: host.width < 1000
                onNavigate: index => host.navigate(index)
            }
            Rectangle {
                height: 24; width: 1
                color: Style.line
                visible: host.width >= 700 && host.reviewing
                Layout.leftMargin: 7; Layout.rightMargin: 10
            }
            Item { Layout.fillWidth: true; visible: !host.reviewing || host.width < 650 }
            ColumnLayout {
                visible: host.reviewing && host.width >= 650
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                spacing: 0
                LabelText {
                    text: host.game.demo ? "Мат Легаля" : host.game.w + " — " + host.game.b
                    Layout.fillWidth: true
                    font.weight: Font.DemiBold
                    font.pixelSize: host.width < 720 ? 14 : 16
                }
                LabelText {
                    text: host.game.demo ? "Демопартия" : [host.game.site, host.game.date, host.game.category,
                          host.game.time === "—" ? "" : host.game.time, host.game.opening || host.game.eco].filter(x => x).join("  ·  ") || "PGN"
                    Layout.fillWidth: true
                    font.pixelSize: 12
                    color: Style.secondary
                }
            }
            LabelText {
                visible: host.reviewing && host.width >= 650
                text: host.game.score
                font.weight: Font.Bold
                font.pixelSize: 17
                Layout.rightMargin: 7
            }
            ActionButton {
                objectName: "updateBadge"
                visible: host.updateState.banner && host.width >= 660
                symbol: host.updateState.phase === "waiting" ? "clock" : "download"
                text: host.width < 1230 ? "" : host.updateState.phase === "waiting" ? "После партии" :
                      host.updateState.phase === "loading" ? host.updateState.progress + "%" : host.updateState.version
                tip: "Обновление ChessAnalyze " + host.updateState.version
                compact: true; tone: "accent"
                onClicked: updates.open()
            }
            ActionButton {
                objectName: "menu"
                compact: host.width < 720
                symbol: "more"
                tip: "Действия с партией"
                onClicked: actions.open()
            }
            ActionButton {
                compact: host.width < 720
                objectName: "settingsOpen"
                symbol: "settings"
                tip: "Настройки и обновления"
                tone: host.updateState.banner && host.width < 660 ? "accent" : "ghost"
                onClicked: host.configure()
            }
        }
    }

    ReturnBar {
        id: routeBar
        visible: host.reviewing && origin.page > 0
        x: workspace.x
        width: workspace.width
        lab: host.desk.lab
        onBack: index => host.navigate(index)
    }
    Workspace {
        id: workspace
        visible: host.reviewing
        objectName: "workspace"
        x: host.wide && host.browsing ? host.railWidth : 0
        width: parent.width - x
        y: routeBar.height
        height: parent.height - y
        desk: host.desk
        playback: replayTimer
        onConfigure: host.configure()
        onEnterMoves: moveEntry.open()
        onShowGrade: gradeDetails.open()
        onShowTotals: gradeSummary.open()
        onBrowseLosses: {
            replayTimer.stop()
            losses.open()
        }
    }

    DataSpace {
        id: dataSpace
        desk: host.desk
        page: host.page
        visible: !host.reviewing
        anchors.fill: parent
        anchors.margins: host.width > 900 ? 20 : 11
        onConfigure: host.configure()
        onLoadFile: pgnFile.open()
        onLoadMonths: range.open()
        onSelectRange: site => { host.desk.shelf.setRangeSite(site); range.open() }
        onArchive: host.navigate(1)
        onPosition: { host.desk.explore(); host.navigate(3) }
    }
    PanelPopup {
        id: markConfirmation
        property string move
        title: "Сохранить вариант с пометкой?"
        onClosed: host.desk.acceptMark(false)
        LabelText {
            Layout.fillWidth: true; wrapMode: Text.Wrap
            text: "Сейчас вы смотрите линию Stockfish. В ваши варианты попадут ходы до " +
                  markConfirmation.move + " включительно. Остальные ходы останутся в просмотре."
        }
        RowLayout {
            Layout.alignment: Qt.AlignRight
            ActionButton { text: "Отмена"; onClicked: markConfirmation.close() }
            ActionButton {
                text: "Сохранить с пометкой"; tone: "primary"; objectName: "saveMark"
                onClicked: { host.desk.acceptMark(true); markConfirmation.close() }
            }
        }
    }
    PanelPopup {
        id: unsavedDialog
        title: "Изменения не сохранены"
        LabelText {
            text: "Библиотека недоступна для записи. Если закрыть окно сейчас, последние изменения в вариантах будут потеряны."
            Layout.fillWidth: true; wrapMode: Text.Wrap
        }
        RowLayout {
            Layout.alignment: Qt.AlignRight
            ActionButton {
                text: "Закрыть без сохранения"; tone: "alert"; compact: true
                onClicked: { host.discardChanges = true; host.close() }
            }
            ActionButton {
                text: "Повторить"; tone: "primary"; compact: true
                onClicked: if (host.desk.retrySave()) { unsavedDialog.close(); host.close() }
            }
        }
    }

    PanelPopup {
        id: moveEntry
        title: marking ? "Пометка на доске" : "Ввести продолжение"
        property bool marking: false
        property string diagnostic: ""
        onOpened: {
            marking = false
            diagnostic = ""
            notation.clear()
            notation.forceActiveFocus()
        }
        function apply() {
            diagnostic = marking ? host.desk.enterMark(notation.text) : host.desk.enterMoves(notation.text)
            if (diagnostic) notation.forceActiveFocus()
            else { close(); workspace.forceActiveFocus(); workspace.contentY = 0 }
        }
        TabPair {
            objectName: "entryMode"
            Layout.fillWidth: true
            firstLabel: "Ходы"
            secondLabel: "Стрелка или поле"
            second: moveEntry.marking
            onSelected: second => {
                moveEntry.marking = second
                moveEntry.diagnostic = ""
                notation.clear()
                notation.forceActiveFocus()
            }
        }
        LabelText {
            Layout.fillWidth: true; wrapMode: Text.Wrap
            text: moveEntry.marking ?
                  "Введите два поля для стрелки или одно поле для отметки. Повторный ввод уберёт пометку." :
                  (host.desk.position.turn === "w" ? "Ход белых." : "Ход чёрных.") +
                  " Введите ход или линию через пробел в нотации SAN или UCI."
            color: Style.secondary
        }
        Field {
            id: notation
            objectName: "notation"
            Layout.fillWidth: true
            placeholderText: moveEntry.marking ? "Например, b8 d7 или d7" : "Например, e4 e5 Nf3 или e2e4 e7e5"
            maximumLength: 1800
            onAccepted: moveEntry.apply()
        }
        LabelText {
            visible: !!text; Layout.fillWidth: true; wrapMode: Text.Wrap
            text: moveEntry.diagnostic; font.pixelSize: 13; color: Style.warn
        }
        ActionButton {
            objectName: "submitMoves"
            Layout.alignment: Qt.AlignRight
            text: "Применить"; tone: "primary"
            onClicked: moveEntry.apply()
        }
    }
    RangePopup {
        id: range
        desk: host.desk
        onSaved: mark => {
            host.desk.lab.useImport(mark)
            dataSpace.openArchive()
        }
    }
    ImportPopup { id: importPreview; manager: host.desk.importer }

    GradeSummary {
        id: gradeSummary
        desk: host.desk
        onSelected: { workspace.contentY = 0; workspace.forceActiveFocus() }
    }
    GradeDetails {
        id: gradeDetails
        desk: host.desk
    }

    LossPopup {
        id: losses
        desk: host.desk
        onSelected: workspace.contentY = 0
    }

    Rectangle {
        anchors.fill: parent
        color: "#5c0b2239"
        visible: host.flyout
        MouseArea { anchors.fill: parent; onClicked: host.browse(false) }
    }
    ArchivePanel {
        id: panel
        visible: host.browsing
        desk: host.desk
        width: host.railWidth
        height: parent.height
        overlay: !host.wide
        onDismiss: {
            if (!host.wide) host.browse(false)
            workspace.forceActiveFocus()
        }
        onImportPgn: pgnFile.open()
        onChooseRange: range.open()
        onPastePgn: paste.open()
        onShowProfile: {
            replayTimer.stop()
            host.desk.shelf.loadProfile()
            profile.open()
        }
        onSaveMonth: {
            exportFile.kind = "month"
            exportFile.open()
        }
        onRemoveRequested: (id, name) => host.removeGame(id,name)
    }

    DropArea {
        anchors.fill: parent
        enabled: !host.dialogOpen
        onEntered: drag => drag.accepted = drag.hasUrls && drag.urls.length === 1 &&
                            drag.urls[0].toString().toLowerCase().endsWith(".pgn")
        onDropped: drop => {
            if (drop.hasUrls && drop.urls.length === 1 && host.desk.importFile(drop.urls[0])) {
                drop.acceptProposedAction()
                host.flyout = false
                if (!host.desk.importer.state.busy) host.navigate(0)
            }
        }
        Rectangle {
            visible: parent.containsDrag
            anchors.fill: parent
            color: "#e5e3f5ef"; border.width: 3; border.color: Style.accent
            LabelText {
                anchors.centerIn: parent
                text: "Открыть PGN"
                font.weight: Font.Bold
                font.pixelSize: 20
            }
        }
    }

    Files.FileDialog {
        id: pgnFile
        title: "Открыть партии PGN"
        nameFilters: ["Шахматная партия (*.pgn *.PGN)", "Все файлы (*)"]
        onAccepted: {
            if (host.desk.importFile(selectedFile)) {
                host.flyout = false
                if (!host.desk.importer.state.busy) host.navigate(0)
            }
        }
    }
    Files.FileDialog {
        id: exportFile
        property string kind: "game"
        fileMode: Files.FileDialog.SaveFile
        defaultSuffix: "pgn"
        title: kind === "month" ? "Сохранить все партии за " + host.desk.shelf.state.month :
               kind === "report" ? "Сохранить разбор с вариантами" :
               kind === "comments" ? "Сохранить разбор с пояснениями" :
               kind === "study" ? "Сохранить свои варианты" :
               kind === "current" ? "Сохранить текущую ветку" : "Сохранить копию партии"
        nameFilters: ["Шахматная партия (*.pgn)"]
        onAccepted: {
            if (kind === "month") host.desk.exportMonth(selectedFile)
            else if (kind === "report") host.desk.exportReport(selectedFile)
            else if (kind === "comments") host.desk.exportComments(selectedFile)
            else if (kind === "study" || kind === "current") host.desk.exportStudy(selectedFile, kind === "current")
            else host.desk.exportFile(selectedFile)
        }
    }

    Menu {
        id: actions
        x: parent.width - width - 18
        y: 1
        width: 264
        padding: 6
        background: Rectangle { radius: 11; border.color: "#cbd8e1"; color: "white" }
        MenuItem { text: "Позиция в дебютах"; icon.source: Style.image("focus"); onTriggered: { host.desk.explore(); host.navigate(3) } }
        MenuItem { text: "Открыть PGN…"; icon.source: Style.image("folder"); onTriggered: pgnFile.open() }
        MenuItem { text: "Вставить PGN…"; icon.source: Style.image("paste"); onTriggered: paste.open() }
        Menu {
            title: "Экспорт PGN"
            icon.source: Style.image("download")
            width: 252
            MenuItem {
                text: "Оригинал партии…"
                onTriggered: { exportFile.kind = "game"; exportFile.open() }
            }
            MenuItem {
                objectName: "exportComments"
                text: "Разбор с пояснениями…"
                enabled: !!host.desk.reports.active?.complete
                onTriggered: { exportFile.kind = "comments"; exportFile.open() }
            }
            MenuItem {
                text: "Разбор и все варианты…"
                enabled: !!host.desk.reports.active?.complete
                onTriggered: { exportFile.kind = "report"; exportFile.open() }
            }
            MenuItem {
                text: "Мои варианты…"
                enabled: host.desk.study.menu.length > 0
                onTriggered: { exportFile.kind = "study"; exportFile.open() }
            }
            MenuItem {
                text: "Текущая ветка…"
                enabled: host.desk.study.custom && !host.desk.position.temporary
                onTriggered: { exportFile.kind = "current"; exportFile.open() }
            }
        }
        MenuItem { text: "Скопировать PGN"; icon.source: Style.image("copy"); onTriggered: host.desk.copy(false) }
        MenuItem { text: "Скопировать FEN"; icon.source: Style.image("copy"); onTriggered: host.desk.copy(true) }
        MenuSeparator {}
        MenuItem { text: "Демопартия"; icon.source: Style.image("chart"); onTriggered: { host.desk.openDemo(); host.navigate(0) } }
        MenuItem { text: "Как пользоваться"; icon.source: Style.image("help"); onTriggered: help.open() }
        MenuItem {
            objectName: "deleteFromMenu"
            text: "Удалить партию…"
            icon.source: Style.image("trash")
            enabled: host.reviewing && !host.game.demo
            onTriggered: host.removeGame(host.game.id,host.game.w + " — " + host.game.b)
        }
    }

    WelcomePopup {
        id: welcome
        desk: host.desk
        onSearch: (site, name) => {
            host.browse(true)
            panel.fromWelcome(site, name)
        }
        onLoadFile: pgnFile.open()
        onRestore: libraries.open()
        onExample: {
            host.desk.openDemo()
            host.desk.select(10)
            host.navigate(0)
        }
    }
    LibraryPopup {
        id: libraries
        locations: host.desk.locations
    }
    UpdatesPopup {
        id: updates
        desk: host.desk
    }
    SettingsPopup {
        id: settings
        onVersions: { toast.close(); settings.close(); updates.open() }
        onManage: { toast.close(); settings.close(); libraries.open() }
        desk: host.desk
        onConfirmClear: { confirm.gameId = 0; confirm.open() }
    }
    component Sheet: Popup {
        width: Math.min(450,host.width - 30)
        anchors.centerIn: parent
        modal: true
        focus: true
        padding: 22
        background: Rectangle { radius: 14; color: "white" }
        Overlay.modal: Rectangle { color: "#510b2239" }
    }
    Sheet {
        id: profile
        readonly property var state: host.desk.shelf.state
        readonly property var player: state.profile
        contentItem: ColumnLayout {
            spacing: 15
            RowLayout {
                Layout.fillWidth: true
                Image { source: Style.image("person"); sourceSize: Qt.size(32,32) }
                LabelText {
                    objectName: "profileName"
                    text: [profile.player.title, profile.player.username || profile.state.name].filter(x => x).join("  ")
                    Layout.fillWidth: true
                    font.pixelSize: 20
                    font.weight: Font.Bold
                }
                ActionButton {
                    symbol: "close"
                    objectName: "closeProfile"
                    tip: "Закрыть"
                    compact: true
                    onClicked: profile.close()
                }
            }
            LabelText {
                visible: !!text
                Layout.fillWidth: true
                color: profile.state.error ? Style.warn : Style.secondary
                text: profile.state.profiling ? "Загрузка профиля…" : profile.state.error || profile.state.notice
                wrapMode: Text.Wrap
            }
            ColumnLayout {
                Layout.fillWidth: true
                visible: !!profile.player.username
                spacing: 11
                Repeater {
                    model: [
                        ["Имя", profile.player.name],
                        ["Страна", profile.player.country],
                        ["На Chess.com с", profile.player.joined],
                        ["Подписчики", profile.player.followers != null ? Style.count(profile.player.followers) : ""]
                    ]
                    delegate: RowLayout {
                        id: field
                        required property var modelData
                        Layout.fillWidth: true
                        visible: !!modelData[1]
                        LabelText {
                            Layout.preferredWidth: 140
                            text: field.modelData[0]
                            color: Style.secondary
                        }
                        LabelText {
                            Layout.fillWidth: true
                            text: field.modelData[1] || ""
                            font.weight: Font.DemiBold
                            horizontalAlignment: Text.AlignRight
                        }
                    }
                }
            }
            ActionButton {
                Layout.alignment: Qt.AlignRight
                text: "Открыть на Chess.com"
                tone: "accent"
                onClicked: Qt.openUrlExternally("https://www.chess.com/member/" + profile.state.name)
            }
        }
    }

    Sheet {
        id: confirm
        property int gameId: 0
        property string name: ""
        contentItem: ColumnLayout {
            spacing: 14
            LabelText {
                text: confirm.gameId ? "Удалить партию?" : "Очистить кэш?"
                font.weight: Font.Bold
                font.pixelSize: 19
            }
            LabelText {
                text: confirm.gameId ? confirm.name + "\nПартия, отчёты, варианты и пометки будут удалены с этого устройства. Исходный файл останется на диске." :
                    "При следующем поиске приложение заново запросит данные площадки. Партии и отчёты останутся на устройстве."
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                color: Style.secondary
            }
            RowLayout {
                Layout.alignment: Qt.AlignRight
                ActionButton { text: "Отмена"; onClicked: confirm.close() }
                ActionButton {
                    text: confirm.gameId ? "Удалить" : "Очистить"
                    objectName: "confirmDelete"
                    tone: "danger"
                    onClicked: {
                        if (confirm.gameId) host.desk.remove(confirm.gameId)
                        else host.desk.clearCache()
                        confirm.close()
                    }
                }
            }
        }
    }

    Sheet {
        id: paste
        objectName: "pasteWindow"
        width: Math.min(590, host.width - 30)
        onOpened: editor.forceActiveFocus()
        contentItem: ColumnLayout {
            spacing: 14
            LabelText { text: "Вставить PGN"; font.pixelSize: 20; font.weight: Font.Bold }
            LabelText {
                Layout.fillWidth: true
                text: "Вставьте одну или несколько завершённых партий."
                wrapMode: Text.Wrap
                color: Style.secondary
            }
            ScrollView {
                Layout.fillWidth: true
                Layout.preferredHeight: Math.min(host.height * 0.42, 270)
                TextArea {
                    id: editor
                    objectName: "pgnEditor"
                    wrapMode: TextEdit.Wrap
                    textFormat: TextEdit.PlainText
                    selectByMouse: true
                    font.pixelSize: 14
                    padding: 10
                    background: Rectangle { radius: 8; color: Style.mist; border.color: Style.accent }
                }
            }
            RowLayout {
                Layout.alignment: Qt.AlignRight
                ActionButton { text: "Отмена"; onClicked: paste.close() }
                ActionButton {
                    text: "Открыть"
                    objectName: "pasteSubmit"
                    tone: "primary"
                    enabled: !!editor.text.trim()
                    onClicked: {
                        if (host.desk.importText(editor.text)) {
                            paste.close()
                            editor.clear()
                            host.flyout = false
                            if (!host.desk.importer.state.busy) host.navigate(0)
                        }
                    }
                }
            }
        }
    }

    PanelPopup {
        id: help
        title: "Как пользоваться"
        preferredWidth: 558
        Repeater {
            model: [
                ["Разбор","Найдите игрока на Chess.com или Lichess, вставьте ссылку на партию Lichess или откройте PGN. Оценки даны за белых. Цифры у ходов показывают потери ожидаемого результата в процентных пунктах."],
                ["Оценка хода","Знак у хода показывает категорию. «Почему?» открывает расчёт. «Ответ» показывает возможность соперника после хода, «Вместо» — рекомендацию до хода. Нажмите «Итоги» и выберите число, чтобы просмотреть ходы одной категории. Переключатель категорий есть в настройках."],
                ["Свой вариант","Сыграйте ход кликами или перетащите фигуру. Кнопка «До» с номером хода возвращает на развилку. Esc показывает сыгранный ход. Правой кнопкой можно рисовать стрелки и отмечать поля. Для ввода с клавиатуры нажмите Ctrl+M и выберите «Стрелка или поле». Повторите действие, чтобы снять пометку."],
                ["Линии Stockfish","Нажатие на ход открывает просмотр. Чтобы оставить его в дереве, выберите «Сохранить до…», продолжите на доске или добавьте пометку. Кнопка «К партии» восстанавливает сыгранную позицию."],
                ["Архив","Выберите игрока, период и другие фильтры. В «Моих аккаунтах» можно связать свои ники на разных площадках. Отметьте партии или запустите разбор всей выборки. Очередь можно продолжить после перезапуска."],
                ["Статистика","Выберите игрока и профиль Stockfish. В «Категориях» можно отметить несколько меток и отобрать примеры по мотиву. «К примерам» возвращает к той же строке с сохранением фильтров."],
                ["Повторения","Выберите событие и ход. В широком окне «Ответ» начинается после ошибки, «Вместо» — перед ней. Стрелки ← и → листают вариант, Esc возвращает к партии. Enter на примере открывает полный разбор."],
                ["Сверка отчётов","Нажмите «Почему?» → «Сравнить отчёты». Для сравнения нужны два готовых отчёта. Можно проверить рекомендации, условия расчёта и первое различие вариантов без смены профиля."],
                ["Экспорт PGN","После завершения расчёта выберите «Разбор с пояснениями» в меню экспорта. Категории и русские комментарии появятся у ходов партии. Оригинал сохранится отдельно."],
                ["Дебюты","Нажмите на ход, чтобы перейти по дереву. Значок архива открывает партии. Для проверки своего хода выберите «Свой вариант»."],
                ["Клавиатура","← / →   По ходам     •     Home / End   В начало или конец\nПробел   Автопросмотр     •     F   Поворот доски\nV   Свой вариант     •     Esc   К сыгранному ходу\nCtrl+M   Ввести ходы     •     Ctrl+B   Закладка\nCtrl+Z / Ctrl+Shift+Z   Назад / вперёд по ветке\nAlt+←   К списку     •     Alt+↑ / Alt+↓   Соседние примеры\nCtrl+1…4   Вкладки     •     Ctrl+L   Найти игрока\nCtrl+O   Открыть PGN     •     F11   Полный экран\nCtrl+Q   Завершить работу"]
            ]
            delegate: ColumnLayout {
                id: paragraph
                required property var modelData
                Layout.fillWidth: true
                spacing: 5
                LabelText { text: paragraph.modelData[0]; font.weight: Font.Bold }
                LabelText {
                    text: paragraph.modelData[1]
                    Layout.fillWidth: true; wrapMode: Text.Wrap
                    font.pixelSize: 13; color: Style.secondary; lineHeight: 1.16
                }
            }
        }
        ActionButton { Layout.alignment: Qt.AlignRight; text: "Закрыть"; tone: "primary"; onClicked: help.close() }
    }

    Popup {
        id: toast
        property string message
        property bool error
        width: Math.min(contentItem.implicitWidth + padding * 2, host.width - 50, 590)
        y: parent.height - height - 20
        x: (parent.width - width) / 2
        padding: 15
        z: 500
        closePolicy: Popup.NoAutoClose
        background: Rectangle { radius: 10; color: toast.error ? "#843b22" : Style.ink }
        contentItem: LabelText {
            text: toast.message
            color: "white"
            wrapMode: Text.Wrap
            MouseArea { anchors.fill: parent; onClicked: toast.close() }
        }
    }
    Timer { id: toastTimer; interval: toast.error ? 5800 : 2800; onTriggered: toast.close() }
}
