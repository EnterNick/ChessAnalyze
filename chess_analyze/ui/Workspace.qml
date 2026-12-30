pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

Flickable {
    id: space
    required property var desk
    required property var playback
    signal configure()
    signal enterMoves()
    signal browseLosses()
    signal showGrade()
    signal showTotals()
    readonly property bool promoting: board.promoting || details.dialogOpen
    readonly property bool selectedPiece: board.selected >= 0
    property alias confirmingCut: details.confirmingCut
    readonly property bool exploring: position.preview
    onExploringChanged: revealBoard()
    function clearInput() { board.clearInput() }
    readonly property bool stacked: width < 838
    readonly property real edge: stacked ? 12 : Math.min(24, Math.max(12, width * 0.016))
    readonly property real gap: edge * 1.4
    readonly property real paneWidth: stacked ? Math.min(width - 2*edge, 660)
                                            : Math.max(397, Math.min(490, width * 0.406))
    readonly property real playerHeight: height >= 800 ? 38 : 32
    readonly property real chartHeight: stacked ? 99 : Math.max(73, Math.min(112, height * 0.129))
    readonly property real gauge: 19
    readonly property real room: Math.min(width - paneWidth - gap - 2*edge - gauge,
                                         height - playerHeight * 2 - chartHeight - edge - 86)
    readonly property int side: Math.floor(stacked ? Math.min(paneWidth - gauge, Math.max(218, Math.min(height - 150, height * 0.68)))
                                                 : Math.max(room, 280))
    readonly property real compositionWidth: stacked ? paneWidth : side + gauge + gap + paneWidth
    readonly property real start: (width - compositionWidth) / 2
    readonly property var position: desk.position
    readonly property var game: desk.game
    property int activePly: position.ply
    property int branchPly: position.branch
    property int studyPly: desk.study.index
    readonly property int previewStep: position.step
    onPreviewStepChanged: revealBoard()
    onStudyPlyChanged: if (position.study) revealBoard()

    function revealBoard() {
        if (stacked && contentY > 26) contentY = 0
    }
    onActivePlyChanged: revealBoard()
    onBranchPlyChanged: revealBoard()

    clip: true
    boundsBehavior: Flickable.StopAtBounds
    contentWidth: width
    contentHeight: Math.max(height, details.y + details.height + edge, boardArea.height + edge)
    ScrollBar.vertical: ScrollBar { visible: space.contentHeight > space.height }

    component Player: RowLayout {
        required property string side
        property bool lower: false
        readonly property string clockValue: space.position.clocks[side]
        readonly property bool onTurn: space.position.turn === side &&
            (!space.position.atEnd || space.position.preview)
        spacing: parent.width < 430 ? 6 : 9
        Rectangle {
            implicitHeight: 17; implicitWidth: 17; radius: 9
            color: parent.side === "w" ? "white" : Style.ink
            border.width: parent.side === "w" ? 1.5 : 0
            border.color: "#8195a9"
        }
        LabelText {
            text: space.game[parent.side]
            font.pixelSize: 16
            font.weight: Font.DemiBold
            Layout.minimumWidth: 0
            Layout.fillWidth: true
            Layout.maximumWidth: parent.width * (space.stacked && parent.lower ? 0.32 : 0.43)
        }
        LabelText {
            text: space.game[parent.side + "Rating"]
            visible: text !== "" && (!parent.lower || parent.width >= 460)
            font.pixelSize: 13
            color: Style.secondary
        }
        Rectangle {
            visible: parent.onTurn
            implicitWidth: 8; implicitHeight: 8; radius: 4
            color: Style.accent
        }
        Item { Layout.fillWidth: true }
        LabelText {
            visible: !parent.lower && space.width < 650 && !!space.game.site
            text: space.game.site
            color: Style.secondary; font.pixelSize: 12
        }
        LabelText {
            visible: text !== "" && !space.position.preview && (!parent.lower || parent.width >= 475)
            text: parent.clockValue
            font.weight: Font.DemiBold
            color: Style.ink
        }
        LabelText {
            visible: parent.lower && !!text
            Layout.maximumWidth: parent.width * 0.33
            readonly property string evaluation: space.position.study && space.desk.probe.state.score ?
                space.desk.probe.state.score : space.position.eval
            text: evaluation ? evaluation + " за белых" :
                  space.position.study && space.desk.probe.state.busy ? "Поиск…" :
                  space.position.temporary ? "Без оценки" : ""
            font.pixelSize: 14; font.weight: Font.Bold; color: Style.accent
        }
        ActionButton {
            visible: parent.lower && !space.stacked
            objectName: "bookmark"
            text: space.desk.study.marked ? "★" : "☆"
            tip: space.desk.study.marked ? "Убрать закладку" : "Добавить закладку"
            compact: true
            onClicked: space.desk.bookmark()
        }
        ActionButton {
            objectName: "openDetails"
            visible: space.stacked && parent.lower
            text: "Разбор"
            symbol: "down"
            compact: true
            tone: "accent"
            tip: "К разбору и списку ходов"
            onClicked: space.contentY = Math.min(space.contentHeight - space.height, details.y - 6)
        }
        ActionButton {
            objectName: parent.lower ? "rotate" : "topPlayerButton"
            visible: parent.lower
            compact: true
            symbol: "flip"
            tip: "Перевернуть доску (F)"
            onClicked: space.desk.flip()
        }
    }

    Item {
        id: boardArea
        x: (space.stacked ? (space.width - width) / 2 : space.start)
        width: space.stacked ? space.paneWidth : space.side + space.gauge
        readonly property real inset: Math.max(0, (width - space.side - space.gauge) / 2)
        height: chart.y + chart.height
        y: space.stacked ? 4 : height <= space.height ?
             space.contentY + (space.height - height) / 2 : 2
        RowLayout {
            id: lineStatus
            readonly property bool quick: space.stacked && space.desk.categories &&
                !!space.position.grade.key && space.position.grade.key !== "pending" && !space.position.study
            readonly property bool headline: quick && !space.position.preview
            readonly property var subset: space.position.subset
            width: parent.width
            height: 38
            spacing: 5
            LabelText {
                objectName: "lineStatus"
                visible: !lineStatus.headline
                Layout.fillWidth: true
                text: {
                    if (space.position.responding)
                        return space.position.branch ? "Ответ · " + space.position.shown : "Ответ на " + space.position.played
                    if (space.position.branch === 0 && !space.position.study) return "До " + space.position.played
                    if (space.position.branch > 0) return "Вместо · " + space.position.shown
                    return space.desk.study.source + " · " + space.position.shown
                }
                font.pixelSize: parent.width < 380 ? 13 : 15
                font.weight: Font.Bold
                color: space.position.temporary ? Style.engine :
                       space.position.study ? Style.accent : Style.ink
            }
            ActionButton {
                objectName: "quickGrade"
                visible: lineStatus.headline
                Layout.fillWidth: true
                Layout.minimumWidth: 75
                compact: true; tone: "outline"
                leftPadding: 8; rightPadding: 8
                tip: "Как получена оценка"
                Accessible.name: space.position.played + " · " + (space.position.grade.title || "") + ". " + tip
                contentItem: RowLayout {
                    spacing: 5
                    GradeBadge { grade: space.position.grade; size: 20 }
                    LabelText {
                        font.weight: Font.Bold; font.pixelSize: 13
                        text: space.position.played
                    }
                    LabelText {
                        Layout.fillWidth: true
                        text: (space.position.grade.title || "") + (lineStatus.subset.count ?
                            " · " + (lineStatus.subset.index + 1) + "/" + lineStatus.subset.count : "")
                        color: space.position.grade.color || Style.ink
                        font.pixelSize: 13
                    }
                }
                onClicked: space.showGrade()
            }
            ActionButton {
                objectName: "quickClear"
                visible: lineStatus.headline && !!lineStatus.subset.count
                compact: true; symbol: "close"
                tip: "Показать все ходы"
                onClicked: space.desk.selectCategory("", "")
            }
            ActionButton {
                objectName: "quickReply"
                visible: lineStatus.quick && !!space.position.response.length && !space.position.responding
                text: "Ответ"; compact: true; tone: "outline"
                foreground: "#a61836"
                tip: "Посмотреть ответ соперника"
                onClicked: space.desk.respond(0)
            }
            ActionButton {
                objectName: "quickAlternative"
                visible: lineStatus.quick && !!space.position.line.length &&
                         (space.position.responding || !space.position.preview)
                text: space.position.played === space.position.recommended ? "До хода" : "Вместо"
                tip: "Сравнить с рекомендацией Stockfish"
                compact: true; tone: "accent"
                onClicked: space.desk.compare(0)
            }
            ActionButton {
                objectName: "exitStudy"
                visible: space.position.preview
                compact: true; tone: "primary"
                text: "К партии · " + space.position.played
                tip: "Вернуться к сыгранной позиции (Esc)"
                onClicked: { space.playback.stop(); space.desk.endStudy(); space.contentY = 0 }
            }
            ActionButton {
                objectName: "resumeLine"
                visible: !space.position.preview && !!space.desk.study.resume
                compact: true; tone: "accent"
                symbol: lineStatus.headline ? "back" : ""
                text: lineStatus.headline ? "" : (parent.width < 385 ? "К ветке · " : "К варианту · ") + space.desk.study.resume
                tip: "Восстановить последнюю позицию варианта · " + space.desk.study.resume
                onClicked: { space.playback.stop(); space.desk.resumeLine() }
            }
        }
        Player {
            id: topPlayer
            y: lineStatus.height
            side: space.desk.flipped ? "w" : "b"
            width: parent.width
            height: space.playerHeight
        }
        Board {
            id: board
            objectName: "board"
            x: boardArea.inset + space.gauge
            y: topPlayer.y + topPlayer.height
            width: space.side; height: width
            desk: space.desk
            onInteracted: { space.playback.stop(); space.forceActiveFocus() }
        }
        EvalBar {
            x: boardArea.inset
            width: 11
            height: board.height
            y: board.y
            desk: space.desk
        }
        Player {
            id: lowerPlayer
            lower: true
            side: space.desk.flipped ? "b" : "w"
            y: board.y + board.height
            width: parent.width
            height: space.playerHeight
        }
        NavigationBar {
            id: compactNav
            desk: space.desk
            playback: space.playback
            height: space.stacked ? 40 : 44
            y: lowerPlayer.y + lowerPlayer.height
            width: parent.width
        }
        ScoreGraph {
            id: chart
            y: compactNav.y + compactNav.height + 6
            width: parent.width
            height: space.chartHeight
            desk: space.desk
        }
    }

    AnalysisPane {
        id: details
        dense: space.position.study || (!space.stacked && space.height < 752)
        onEnterMoves: space.enterMoves()
        x: space.stacked ? space.start : boardArea.x + boardArea.width + space.gap
        y: space.stacked ? boardArea.y + boardArea.height + space.gap : space.edge
        width: space.paneWidth
        height: Math.max(minimum, space.stacked ? 735 : space.height - y*2)
        stacked: space.stacked
        desk: space.desk
        onConfigure: space.configure()
        onBrowseLosses: space.browseLosses()
        onShowGrade: space.showGrade()
        onShowTotals: space.showTotals()
        onShowBoard: { space.contentY = 0; space.forceActiveFocus() }
    }

    Connections {
        target: space.desk
        function onOpened() { space.contentY = 0 }
    }
}
