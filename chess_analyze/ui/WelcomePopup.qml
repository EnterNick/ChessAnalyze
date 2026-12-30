pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Popup {
    id: welcome
    parent: Overlay.overlay
    required property var desk
    signal search(string site, string name)
    signal loadFile()
    signal restore()
    signal example()
    readonly property bool full: width >= 735 && height >= 455
    objectName: "welcome"
    width: Math.min(parent.width - 32, 832)
    height: Math.min(parent.height - 32, 498)
    anchors.centerIn: parent
    padding: 0
    modal: true
    focus: true
    closePolicy: Popup.CloseOnEscape
    background: Rectangle { radius: 19; color: Style.paper; border.color: Style.line }
    Overlay.modal: Rectangle { color: "#ecf2f5" }
    onOpened: nick.forceActiveFocus()
    function find() {
        if (!nick.text.trim()) {
            nick.forceActiveFocus()
            return
        }
        close()
        search(platform.second ? "lichess" : "chess", nick.text.trim())
    }

    contentItem: RowLayout {
        spacing: 0
        Flickable {
            Layout.fillHeight: true
            Layout.fillWidth: true
            Layout.minimumWidth: 0
            contentWidth: width
            contentHeight: form.implicitHeight + 44
            boundsBehavior: Flickable.StopAtBounds
            clip: true
            ScrollBar.vertical: ScrollBar { width: 5 }
            ColumnLayout {
                id: form
                x: welcome.full ? 32 : 22
                y: Math.max(19, (parent.height - implicitHeight) / 2)
                width: parent.width - 2 * x
                spacing: welcome.full ? 13 : 8
                RowLayout {
                    spacing: 9
                    Image { source: Style.image("logo"); sourceSize: Qt.size(34, 34) }
                    LabelText { text: "ChessAnalyze"; font.pixelSize: 18; font.weight: Font.Bold }
                    Item { Layout.fillWidth: true }
                    LabelText { text: welcome.desk.version; color: Style.secondary; font.pixelSize: 13 }
                }
                LabelText {
                    text: "Разбор партии"
                    Layout.topMargin: welcome.full ? 13 : 0
                    font.pixelSize: welcome.full ? 29 : 23
                    font.weight: Font.Bold; font.letterSpacing: -0.65
                }
                TabPair {
                    id: platform
                    Layout.fillWidth: true
                    firstLabel: "Chess.com"; secondLabel: "Lichess"
                    onSelected: selected => { second = selected; nick.forceActiveFocus() }
                }
                Field {
                    id: nick
                    objectName: "firstNickname"
                    Layout.fillWidth: true
                    maximumLength: 160
                    placeholderText: platform.second ? "Ник или ссылка на партию Lichess" : "Ваш ник на Chess.com"
                    Accessible.name: placeholderText
                    onAccepted: welcome.find()
                }
                ActionButton {
                    objectName: "firstSearch"
                    Layout.fillWidth: true
                    text: "Найти мои партии"; symbol: "search"; tone: "primary"
                    onClicked: welcome.find()
                }
                RowLayout {
                    Layout.fillWidth: true
                    ActionButton {
                        objectName: "firstPgn"
                        Layout.fillWidth: true
                        text: "Открыть PGN"; symbol: "folder"; tone: "outline"
                        onClicked: { welcome.close(); welcome.loadFile() }
                    }
                    ActionButton {
                        visible: !welcome.full
                        Layout.fillWidth: true; objectName: "firstDemoCompact"
                        text: "Пример"; symbol: "play"; tone: "accent"
                        onClicked: { welcome.close(); welcome.example() }
                    }
                }
                ActionButton {
                    objectName: "firstRestore"
                    Layout.alignment: Qt.AlignHCenter
                    text: "У меня уже есть библиотека"; symbol: "archive"; compact: true
                    foreground: Style.accent
                    onClicked: welcome.restore()
                }
                Rectangle { Layout.fillWidth: true; height: 1; color: Style.line }
                OptionCheck {
                    id: daily
                    objectName: "firstAutomatic"
                    enabled: !welcome.desk.updates.state.busy
                    checked: welcome.desk.updates.state.automatic
                    text: "Проверять обновления раз в сутки"
                    font.family: Style.family; font.pixelSize: 13
                    palette.windowText: Style.ink; palette.highlight: Style.accent
                    onToggled: welcome.desk.updates.option("automatic", checked)
                }
            }
        }
        Rectangle {
            visible: welcome.full
            Layout.preferredWidth: Math.round(welcome.width * 0.438)
            Layout.fillHeight: true
            radius: 19
            color: Style.ink
            Rectangle { width: parent.radius; height: parent.height; color: parent.color }
            ColumnLayout {
                anchors.centerIn: parent
                width: parent.width - 60
                spacing: 12
                LabelText {
                    text: "ДЕМОПАРТИЯ"; color: "#82ddce"
                    font.pixelSize: 11; font.weight: Font.Bold; font.letterSpacing: 1.5
                }
                LabelText { text: "Мат Легаля"; color: "white"; font.pixelSize: 22; font.weight: Font.Bold }
                Grid {
                    id: position
                    readonly property int square: Math.floor(Math.min(parent.width, welcome.height - 190) / 8)
                    readonly property string pieces: "rn.qkbnrppp..p.p...p..p.....N.....B.P.....N.....PPPP.PPPR.BbK..R"
                    columns: 8
                    Layout.alignment: Qt.AlignHCenter
                    Accessible.role: Accessible.Graphic
                    Accessible.name: "Позиция после пятого хода чёрных, ферзь белых взят на d1"
                    Repeater {
                        model: 64
                        delegate: Rectangle {
                            required property int index
                            readonly property string piece: position.pieces.charAt(index)
                            width: position.square; height: width
                            color: index === 59 || index === 38 ? "#ffda84" :
                                (index + Math.floor(index / 8)) % 2 === 0 ? "#eef5e5" : "#6e9d8e"
                            Image {
                                anchors.fill: parent; anchors.margins: 1
                                source: parent.piece === "." ? "" : Style.image(
                                    (parent.piece === parent.piece.toLowerCase() ? "b" : "w") + parent.piece.toLowerCase())
                                sourceSize: Qt.size(84,84)
                            }
                        }
                    }
                }
                LabelText {
                    Layout.fillWidth: true
                    text: "5… Bxd1   ·   Ход белых"
                    color: "#cedcea"; font.pixelSize: 13
                }
                ActionButton {
                    objectName: "firstDemo"; Layout.fillWidth: true
                    text: "Посмотреть разбор"; symbol: "play"; tone: "accent"
                    onClicked: { welcome.close(); welcome.example() }
                }
            }
        }
    }
}
