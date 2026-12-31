pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts

Rectangle {
    id: panel
    required property var desk
    required property bool dense
    signal enterMoves()
    signal showGrade()
    signal showBoard()
    readonly property var pos: desk.position
    readonly property var tree: desk.study
    readonly property bool editing: pos.study
    readonly property bool graded: !editing && desk.categories && !!pos.grade.key
    readonly property bool hasReply: graded && pos.response.length > 0
    readonly property bool temporary: pos.temporary
    readonly property bool known: temporary && tree.known != null
    readonly property bool canCompare: !!pos.line.length && pos.ply > 0
    readonly property int node: tree.index
    property bool confirming: false
    onNodeChanged: confirming = false
    onTemporaryChanged: confirming = false

    function choose(action) { action(); panel.showBoard() }
    color: Style.paper
    radius: 14
    implicitHeight: body.implicitHeight + (dense ? 18 : 24)
    ColumnLayout {
        id: body
        width: panel.width - 26
        anchors.centerIn: parent
        spacing: panel.dense ? 5 : 8
        RowLayout {
            visible: panel.graded
            Layout.fillWidth: true
            spacing: 7
            LabelText {
                text: panel.pos.played
                font.pixelSize: panel.dense ? 16 : 18; font.weight: Font.Bold
                Layout.maximumWidth: panel.width * 0.32
            }
            GradeBadge { grade: panel.pos.grade; size: 23 }
            LabelText {
                Layout.fillWidth: true
                text: (panel.pos.grade.title || "") +
                      (panel.pos.grade.status === "confirmed" ? " · проверено" : "")
                wrapMode: Text.Wrap
                font.pixelSize: panel.dense ? 15 : 16
                font.weight: Font.Bold; color: panel.pos.grade.color || Style.ink
            }
            ActionButton {
                objectName: "gradeDetails"
                visible: panel.pos.grade.key !== "pending"
                text: "Почему?"
                tip: panel.pos.grade.canCheck ? "Пояснение и проверка хода" : "Как получена оценка хода"
                compact: true; tone: "outline"
                onClicked: panel.showGrade()
            }
        }
        LabelText {
            objectName: "gradeExplanation"
            visible: panel.graded
            Layout.fillWidth: true
            text: Style.prose(panel.pos.grade.text)
            wrapMode: Text.Wrap
            font.pixelSize: panel.dense ? 13 : 14
        }
        RowLayout {
            visible: !panel.graded
            Layout.fillWidth: true
            spacing: 5
            LabelText {
                Layout.fillWidth: true
                font.pixelSize: panel.dense ? 15 : 16
                font.weight: Font.Bold
                text: panel.tree.base ? "После " + panel.tree.baseTitle : "Начало партии"
            }
            ActionButton {
                objectName: panel.graded ? "" : "compare"
                visible: !panel.editing && panel.canCompare && !panel.pos.preview
                compact: true; tone: "outline"
                text: "Сравнить"
                tip: "Сравнить стрелками из одной позиции"
                onClicked: panel.choose(() => panel.desk.compare(0))
            }
            ActionButton {
                objectName: panel.graded ? "" : "studyBefore"
                visible: !panel.editing && panel.pos.ply > 0 && panel.pos.branch !== 0
                compact: true; tone: "accent"
                text: "До " + panel.pos.played
                tip: "Показать позицию перед " + panel.pos.played + " и сыграть свой ход"
                onClicked: panel.choose(() => panel.desk.startStudy(true))
            }
            ActionButton {
                objectName: "studyRoot"
                compact: true; tone: "outline"
                visible: panel.editing && (panel.tree.custom || panel.temporary)
                text: "К развилке"
                onClicked: panel.choose(() => panel.desk.visit(panel.tree.base))
            }
            ActionButton {
                objectName: "typeMove"; compact: true
                visible: panel.editing
                text: "Ввести ход"
                tip: "Ввести продолжение с текущей позиции (Ctrl+M)"
                onClicked: panel.enterMoves()
            }
        }
        ColumnLayout {
            Layout.fillWidth: true
            spacing: 1
            BranchStrip {
                label: "Партия"; kind: "recorded"
                visible: items.length > 0
                items: panel.tree.playedLine
                current: panel.pos.preview ? -1 : items.findIndex(row => row.id === panel.pos.ply)
                last: !panel.hasReply && !panel.tree.showReportLine && !panel.tree.variations.length && !panel.tree.liveLine.length
                onChosen: (i, move) => panel.choose(() => panel.desk.select(move.id))
            }
            BranchStrip {
                label: "Ответ"; kind: "reply"
                visible: panel.hasReply
                clickable: true
                atRoot: panel.pos.responding && panel.pos.branch === 0
                items: panel.pos.response
                current: panel.pos.responding ? panel.pos.branch - 1 : -1
                last: !panel.tree.showReportLine && !panel.tree.variations.length
                onRootClicked: panel.choose(() => panel.desk.respond(0))
                onChosen: i => panel.choose(() => panel.desk.respond(i + 1))
            }
            BranchStrip {
                label: panel.graded && panel.pos.played !== panel.pos.recommended ? "Вместо" : "Stockfish"
                kind: "variation"
                visible: panel.tree.showReportLine
                clickable: panel.graded
                atRoot: !panel.pos.responding && panel.pos.branch === 0
                onRootClicked: panel.choose(() => panel.desk.compare(0))
                items: panel.pos.line
                current: panel.pos.responding ? -1 : panel.pos.branch - 1
                last: !panel.tree.variations.length
                onChosen: i => panel.choose(() => panel.desk.compare(i + 1))
            }
            Repeater {
                model: panel.tree.variations
                delegate: BranchStrip {
                    required property int index
                    required property var modelData
                    items: modelData; label: "Моя линия"; kind: "node"
                    last: index === panel.tree.variations.length - 1 && !panel.tree.liveLine.length
                    current: panel.editing && !panel.temporary ? items.findIndex(row => row.id === panel.tree.index) : -1
                    onChosen: (i, move) => panel.choose(() => panel.desk.visit(move.id))
                }
            }
            LabelText {
                Layout.fillWidth: true
                visible: !!panel.tree.liveRoot
                text: "Поиск после " + panel.tree.liveRoot
                font.pixelSize: 12; color: Style.engine
            }
            BranchStrip {
                label: "Stockfish"; kind: "live"
                visible: items.length > 0
                items: panel.tree.liveLine
                current: panel.pos.step - 1
                last: true
                onChosen: i => panel.choose(() => panel.desk.previewStep(i + 1))
            }
        }
        RowLayout {
            visible: panel.temporary && panel.pos.step > 0
            Layout.fillWidth: true
            ActionButton {
                objectName: "saveUntil"
                text: panel.known ? (panel.tree.known <= panel.desk.game.length ?
                      "Открыть в партии" : "Открыть сохранённый") : "Сохранить до " + panel.pos.shown
                tone: "primary"; compact: true
                tip: panel.known ? "Этот ход уже есть в записи" : "Добавить показанный путь в свои варианты"
                onClicked: panel.choose(() => {
                    if (panel.known && panel.tree.known <= panel.desk.game.length) panel.desk.select(panel.tree.known)
                    else panel.desk.savePreview(false)
                })
            }
            ActionButton {
                objectName: "saveEntire"; text: panel.width < 465 ? "Всю линию" : "Сохранить всю линию"
                tone: "outline"; compact: true
                visible: panel.pos.step < panel.tree.previewSize
                tip: "Сохранить все ходы этой линии Stockfish"
                onClicked: panel.choose(() => panel.desk.savePreview(true))
            }
        }
        LabelText {
            visible: !panel.editing && !panel.graded && !panel.pos.line.length && !panel.tree.variations.length
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            color: Style.secondary; font.pixelSize: 13
            text: panel.pos.ply === 0 ? "Выберите ход или сделайте свой на доске." :
                  !panel.desk.reports.active ? "Запустите разбор или сделайте свой ход." :
                  "Для этой позиции пока нет линии движка."
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: 6
            ActionButton {
                objectName: "startStudy"
                visible: !panel.editing
                compact: true
                text: panel.temporary ? "Исследовать" : "Свой вариант"
                tip: "Проверить продолжения с позиции на доске (V)"
                tone: "accent"
                onClicked: panel.choose(() => panel.desk.startStudy(false))
            }
            ActionButton {
                objectName: panel.graded ? "studyBefore" : ""
                visible: panel.graded && (!panel.pos.preview || panel.pos.responding || panel.pos.branch > 0)
                compact: true; tone: "outline"
                text: "До " + panel.pos.played
                tip: "Сыграть свой ход до " + panel.pos.played
                onClicked: panel.choose(() => panel.desk.startStudy(true))
            }
            Choice {
                id: menu
                objectName: panel.editing ? "studyMenu" : "myLines"
                visible: count > 0
                Layout.fillWidth: true
                implicitWidth: 110; implicitHeight: 32
                model: panel.tree.menu
                textRole: "title"
                displayText: "Мои варианты · " + count
                currentIndex: -1
                onActivated: i => {
                    panel.desk.openSaved(model[i].id)
                    panel.forceActiveFocus()
                    panel.showBoard()
                }
            }
            LabelText {
                visible: panel.editing && !menu.visible
                Layout.fillWidth: true
                font.pixelSize: 12; color: Style.secondary
                text: panel.temporary ? "Просмотр линии" : "Сделайте ход на доске"
            }
            ActionButton {
                objectName: "studyBookmark"
                visible: panel.editing; compact: true
                text: panel.tree.marked ? "★" : "☆"
                tone: panel.tree.marked ? "accent" : "outline"
                tip: panel.tree.marked ? "Снять закладку" : "Поставить закладку"
                Accessible.name: tip
                onClicked: panel.desk.bookmark()
            }
            ActionButton {
                objectName: "cutLine"
                visible: panel.editing && !panel.temporary && panel.tree.custom
                compact: true; symbol: "trash"
                tone: panel.confirming ? "danger" : "alert"
                text: panel.confirming ? "Удалить?" : ""
                tip: "Удалить этот ход и его продолжения"
                onClicked: {
                    if (panel.confirming) { panel.confirming = false; panel.desk.cutLine() }
                    else panel.confirming = true
                }
            }
            ActionButton {
                visible: !panel.editing && !menu.visible && (!panel.graded || panel.width >= 414)
                text: "Ввести ходы"
                compact: true; tone: "outline"
                tip: "Ввести продолжение (Ctrl+M)"
                onClicked: panel.enterMoves()
            }
        }
        RowLayout {
            visible: panel.confirming
            Layout.fillWidth: true
            LabelText {
                Layout.fillWidth: true; wrapMode: Text.Wrap
                color: Style.warn; font.pixelSize: 13
                text: "Удалить " + panel.pos.shown + " и все последующие ходы (" + panel.tree.descendants + ")?"
            }
            ActionButton {
                text: "Отмена"; compact: true
                onClicked: panel.confirming = false
            }
        }
        RowLayout {
            visible: !!panel.tree.undo || panel.tree.arrows > 0 || panel.tree.unsaved || (panel.editing && panel.tree.custom && !panel.temporary)
            Layout.fillWidth: true
            LabelText {
                visible: panel.editing || panel.tree.unsaved || !!panel.tree.undo
                color: panel.tree.unsaved ? Style.warn : Style.secondary; font.pixelSize: 12
                Layout.fillWidth: true
                text: panel.tree.unsaved ? "Не сохранено" : panel.temporary ? "Просмотр" : "Сохранено"
            }
            ActionButton {
                objectName: "retrySave"; text: "Повторить"
                visible: panel.tree.unsaved; tone: "alert"; compact: true
                onClicked: panel.desk.retrySave()
            }
            ActionButton {
                objectName: "clearArrows"; text: "Стереть стрелки"; compact: true
                visible: panel.tree.arrows > 0 && (!panel.temporary || panel.known)
                onClicked: panel.desk.clearArrows()
            }
            ActionButton {
                objectName: "undoEdit"; visible: !!panel.tree.undo; compact: true
                text: panel.tree.arrows > 0 || panel.tree.unsaved ? "Отменить" : "Отменить " + panel.tree.undo
                tip: "Отменить " + panel.tree.undo
                symbol: "back"; tone: "outline"
                onClicked: panel.choose(() => panel.desk.undoEdit())
            }
        }
        RowLayout {
            visible: panel.graded && !!(panel.pos.before || panel.pos.after)
            Layout.fillWidth: true
            LabelText {
                Layout.fillWidth: true
                text: (["confirmed", "neutral"].includes(panel.pos.grade.status) ? "Отчёт · " : "") +
                      (panel.pos.before || "—") + " → " + (panel.pos.after || "—") + " за белых"
                font.pixelSize: 13; color: Style.secondary
            }
            LabelText {
                visible: panel.pos.loss != null
                text: "Потеря " + Style.number(panel.pos.loss) + " п.п."
                font.pixelSize: 13
                color: panel.pos.loss > 0 ? Style.warn : Style.secondary
            }
        }
        Rectangle {
            Layout.fillWidth: true; height: 1; color: Style.line
            visible: summary.visible && !panel.graded
        }
        RowLayout {
            id: summary
            Layout.fillWidth: true
            spacing: 12
            visible: panel.pos.ply > 0 && !!(panel.pos.before || panel.pos.after) && !panel.graded
            ColumnLayout {
                Layout.fillWidth: true; spacing: 1
                LabelText {
                    Layout.fillWidth: true
                    text: "В партии · " + panel.pos.played
                    color: Style.secondary; font.pixelSize: 12
                }
                LabelText {
                    Layout.fillWidth: true
                    text: (panel.pos.before || "—") + " → " + (panel.pos.after || "—") + " за белых"
                    font.pixelSize: 14; font.weight: Font.DemiBold
                }
            }
            ColumnLayout {
                spacing: 1
                LabelText {
                    text: "Потеря " + (panel.pos.side === "w" ? "белых" : "чёрных")
                    font.pixelSize: 12; color: Style.secondary
                }
                LabelText {
                    text: panel.pos.loss != null ? Style.number(panel.pos.loss) + " п.п." : "—"
                    color: panel.pos.loss > 0 ? Style.warn : Style.ink
                    font.pixelSize: 15; font.weight: Font.Bold
                }
            }
        }
    }
}
