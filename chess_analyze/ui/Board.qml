pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic

Item {
    id: board
    required property var desk
    readonly property var pos: desk.position
    readonly property bool reversed: desk.flipped
    readonly property real cell: width / 8
    property int previousPly: pos.ply
    property bool marking: true
    property bool readOnly: false
    readonly property bool promoting: promotion.visible
    property int selected: -1
    property var targets: []
    property int origin: -1
    property int pressedAt: -1
    property bool dragging: false
    property bool drawing: false
    property int underMouse: -1
    property real pressX: 0
    property real pressY: 0
    property string lastFen: ""
    property bool wasSelected: false
    signal interacted()

    function square(x, y) {
        if (x < 0 || y < 0 || x >= width || y >= height) return -1
        return indexAt(Math.floor(y / cell) * 8 + Math.floor(x / cell))
    }
    function clearInput() {
        dragging = drawing = false
        origin = selected = pressedAt = underMouse = -1
        targets = []
        arrows.requestPaint()
    }
    function pick(sq) {
        targets = desk.legal(sq)
        selected = targets.length ? sq : -1
    }
    function chooseMove(from, to) {
        const response = desk.move(from, to, "")
        if (response === "promotion") {
            promotion.start = from
            promotion.end = to
            promotion.open()
        }
        clearInput()
    }
    function piece(sq) {
        for (const token of pos.pieces) {
            if (token.at === sq && token.type) {
                const name = token.type.toLowerCase()
                return Style.image((name === token.type ? "b" : "w") + name)
            }
        }
        return ""
    }
    property bool animate: false
    property bool started: false
    property double movedAt: 0

    function file(sq) { return reversed ? 7 - sq % 8 : sq % 8 }
    function rank(sq) { return reversed ? Math.floor(sq / 8) : 7 - Math.floor(sq / 8) }
    function centerX(sq) { return (file(sq) + 0.5) * cell }
    function centerY(sq) { return (rank(sq) + 0.5) * cell }
    function indexAt(i) {
        const col = i % 8
        const row = Math.floor(i / 8)
        return reversed ? row * 8 + 7 - col : (7 - row) * 8 + col
    }

    Accessible.role: Accessible.Graphic
    Accessible.name: "Шахматная доска. " + pos.shown + ". " + pos.fen
    Component.onCompleted: {
        previousPly = pos.ply
        lastFen = pos.fen
        started = true
    }
    onReversedChanged: { animate = false; if (started) clearInput() }
    onWidthChanged: { animate = false; arrows.requestPaint() }
    onPosChanged: {
        if (!started) return
        if (lastFen !== pos.fen) {
            lastFen = pos.fen
            clearInput()
            promotion.close()
        }
        const now = Date.now()
        if (previousPly !== pos.ply) {
            animate = desk.motion && now - movedAt > 130 && Math.abs(previousPly - pos.ply) === 1 && !pos.preview
            movedAt = now
            previousPly = pos.ply
        } else animate = false
        arrows.requestPaint()
    }

    Repeater {
        model: 64
        delegate: Rectangle {
            id: tile
            required property int index
            readonly property int square: board.indexAt(index)
            readonly property bool light: (index % 2 + Math.floor(index / 8)) % 2 === 0
            x: Math.round(index % 8 * board.cell)
            y: Math.round(Math.floor(index / 8) * board.cell)
            width: Math.round((index % 8 + 1) * board.cell) - x
            height: Math.round((Math.floor(index / 8) + 1) * board.cell) - y
            color: {
                if (board.selected === square) return "#5ecab3"
                if (board.dragging && board.underMouse === square &&
                        board.targets.indexOf(square) !== -1) return "#96e4d3"
                if (board.pos.check === square) return "#ee917c"
                for (const arrow of board.pos.arrows) {
                    if (arrow.kind !== "user" && arrow.path.indexOf(square) !== -1)
                        return arrow.kind === "threat" ? "#f6a498" : arrow.kind === "played" ? "#f8bd7d" : "#7bd4bb"
                }
                if (board.pos.last.indexOf(square) !== -1)
                    return board.pos.preview ? "#89d6bf" : light ? "#ffe0a6" : "#e6b878"
                return light ? "#f3e8d4" : "#92aabe"
            }
            LabelText {
                visible: tile.index % 8 === 0
                x: 3
                y: 1
                font.pixelSize: Math.max(9, Math.min(14, board.cell * 0.17))
                font.weight: Font.Bold
                text: Math.floor(tile.square / 8) + 1
                color: "#395168"
            }
            LabelText {
                visible: tile.index >= 56
                anchors.right: parent.right
                anchors.rightMargin: 3
                anchors.bottom: parent.bottom
                anchors.bottomMargin: 1
                font.pixelSize: Math.max(9, Math.min(14, board.cell * 0.17))
                font.weight: Font.Bold
                text: "abcdefgh".charAt(tile.square % 8)
                color: "#395168"
            }
        }
    }

    Repeater {
        model: board.pos.pieces.length
        delegate: Image {
            required property int index
            readonly property var token: board.pos.pieces[index] || {at: -1, type: ""}
            readonly property bool moving: board.pos.last[1] === token.at
            visible: token.at >= 0 && !(board.dragging && token.at === board.origin)
            width: board.cell * 0.99
            height: width
            sourceSize: Qt.size(240, 240)
            source: visible ? Style.image((token.type === token.type.toLowerCase() ? "b" : "w")
                                          + token.type.toLowerCase()) : ""
            x: board.centerX(token.at) - width / 2
            y: board.centerY(token.at) - height / 2
            z: moving ? 2 : 1
            Behavior on x {
                enabled: board.animate
                NumberAnimation { duration: 130; easing.type: Easing.OutCubic }
            }
            Behavior on y {
                enabled: board.animate
                NumberAnimation { duration: 130; easing.type: Easing.OutCubic }
            }
        }
    }

    GradeBadge {
        objectName: board.readOnly ? "previewGrade" : "boardGrade"
        grade: board.pos.grade || ({})
        visible: !!grade.key && grade.key !== "pending" && !board.pos.preview &&
                 board.desk.categories && !board.dragging && board.selected < 0 && target >= 0
        readonly property int target: board.pos.last[1] ?? -1
        size: Math.max(15, Math.min(25, Math.round(board.cell * 0.34)))
        x: Math.min(board.width - width - 1, board.centerX(target) + board.cell * 0.55 - width)
        y: Math.max(1, board.centerY(target) - board.cell * 0.55)
        border.color: Qt.rgba(ink.r, ink.g, ink.b, 0.26); border.width: 1
        z: 3
    }

    Canvas {
        id: arrows
        z: 3
        anchors.fill: parent
        onPaint: {
            const ctx = getContext("2d")
            ctx.clearRect(0, 0, width, height)
            const paths = board.pos.arrows.slice()
            if (board.drawing && board.underMouse >= 0)
                paths.push({path: [board.pressedAt, board.underMouse], kind: "user"})
            for (const a of paths) {
                const x = board.centerX(a.path[0]), y = board.centerY(a.path[0])
                const dx = board.centerX(a.path[1]) - x, dy = board.centerY(a.path[1]) - y
                const len = Math.sqrt(dx * dx + dy * dy) / board.cell
                ctx.save()
                ctx.translate(x, y)
                if (len === 0) {
                    ctx.beginPath()
                    ctx.arc(0, 0, board.cell * 0.44, 0, 2 * Math.PI)
                    ctx.lineWidth = board.cell * 0.08
                    ctx.strokeStyle = a.kind === "threat" ? "#a61836" : "#b04840a9"
                    ctx.stroke()
                    ctx.restore()
                    continue
                }
                ctx.rotate(Math.atan2(dy, dx))
                ctx.scale(board.cell, board.cell)
                const tip = len - 0.13
                ctx.fillStyle = a.kind === "user" ? "#cc4840a9" : a.kind === "threat" ? "#b82742" :
                                a.kind === "played" ? "#b94915" : "#00675a"
                ctx.strokeStyle = "#fbfaf0"
                ctx.lineWidth = 0.014
                ctx.beginPath()
                ctx.moveTo(0.25, -0.064)
                ctx.lineTo(tip - 0.29, -0.064)
                ctx.lineTo(tip - 0.29, -0.18)
                ctx.lineTo(tip, 0)
                ctx.lineTo(tip - 0.29, 0.18)
                ctx.lineTo(tip - 0.29, 0.064)
                ctx.lineTo(0.25, 0.064)
                ctx.closePath()
                ctx.stroke()
                ctx.fill()
                ctx.restore()
            }
        }
    }
    Repeater {
        model: board.targets
        delegate: Rectangle {
            required property int modelData
            readonly property bool capture: !!board.piece(modelData)
            x: board.centerX(modelData) - width / 2
            y: board.centerY(modelData) - width / 2
            width: board.cell * (capture ? 0.91 : 0.29)
            height: width
            radius: width / 2
            color: capture ? "transparent" : "#8610514e"
            border.width: capture ? Math.max(3, board.cell * 0.078) : 0
            border.color: "#ac0c635a"
            z: 4
        }
    }

    MouseArea {
        id: input
        objectName: board.readOnly ? "previewInput" : "boardInput"
        enabled: !board.readOnly
        anchors.fill: parent
        z: 5
        acceptedButtons: board.marking ? Qt.LeftButton | Qt.RightButton : Qt.LeftButton
        preventStealing: true
        cursorShape: board.dragging ? Qt.ClosedHandCursor : Qt.PointingHandCursor
        onPressed: mouse => {
            board.forceActiveFocus()
            board.interacted()
            const sq = board.square(mouse.x, mouse.y)
            board.pressedAt = sq
            board.pressX = mouse.x
            board.pressY = mouse.y
            board.wasSelected = sq === board.selected
            if (mouse.button === Qt.RightButton) {
                board.drawing = true
                board.underMouse = sq
                arrows.requestPaint()
            } else {
                if (board.targets.indexOf(sq) < 0)
                    board.pick(sq)
                board.origin = board.selected
            }
        }
        onPositionChanged: mouse => {
            if (!pressed) return
            board.underMouse = board.square(mouse.x, mouse.y)
            if (board.drawing) arrows.requestPaint()
            else if (board.origin >= 0 && board.pressedAt === board.origin &&
                     Math.abs(mouse.x - board.pressX) + Math.abs(mouse.y - board.pressY) >= 5)
                board.dragging = true
        }
        onReleased: mouse => {
            const to = board.square(mouse.x, mouse.y)
            if (board.drawing) {
                if (to >= 0) board.desk.arrow(board.pressedAt, to)
                board.clearInput()
            } else if (board.origin >= 0 && board.targets.indexOf(to) >= 0) {
                board.chooseMove(board.origin, to)
            } else if (board.wasSelected || board.dragging || to < 0) {
                board.clearInput()
            }
        }
        onCanceled: board.clearInput()
    }
    Image {
        visible: board.dragging
        source: visible ? board.piece(board.origin) : ""
        width: board.cell * 1.08
        height: width
        sourceSize: Qt.size(240, 240)
        x: input.mouseX - width / 2
        y: input.mouseY - height / 2
        z: 6
    }
    Popup {
        id: promotion
        property int start
        property int end
        anchors.centerIn: Overlay.overlay
        padding: 14
        focus: true
        modal: true
        background: Rectangle { radius: 12; color: "white"; border.color: Style.line }
        contentItem: Column {
            spacing: 8
            LabelText { text: "Превращение пешки"; font.weight: Font.Bold }
            Row {
                spacing: 6
                Repeater {
                    model: ["q", "r", "b", "n"]
                    delegate: ActionButton {
                        required property string modelData
                        required property int index
                        objectName: "promote_" + modelData
                        width: 54
                        height: width
                        tone: "outline"
                        tip: ["Ферзь", "Ладья", "Слон", "Конь"][index]
                        icon.width: 48
                        icon.height: 48
                        icon.color: "transparent"
                        symbol: board.pos.turn + modelData
                        onClicked: {
                            promotion.close()
                            board.desk.move(promotion.start, promotion.end, modelData)
                        }
                    }
                }
            }
        }
    }
}
