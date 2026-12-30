pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts

PanelPopup {
    id: pop
    required property var lab
    readonly property var filters: lab.filters
    readonly property var linked: filters.linked
    readonly property bool connected: !!linked.chess && !!linked.lichess
    readonly property var chess: choices("chess")
    readonly property var lichess: choices("lichess")
    property string first: ""
    property string second: ""
    property bool removing: false
    readonly property var a: chess.find(r => r.key === first)
    readonly property var b: lichess.find(r => r.key === second)
    signal loadRequested(string site)
    title: removing ? "Снять связь аккаунтов?" : "Мои аккаунты"
    preferredWidth: 514
    function choices(site) {
        return filters.accounts.filter(row => row.site === site).map(row =>
            ({key:row.key, label:row.name + "   ·   " + row.count, count:row.count, name:row.name}))
    }
    onOpened: {
        removing = false
        const current = filters.player
        first = linked.chess || (current.startsWith("chess:") ? current : "")
        second = linked.lichess || (current.startsWith("lichess:") ? current : "")
    }
    LabelText {
        Layout.fillWidth: true
        text: pop.removing ? "«Мои партии» исчезнут из списка. Все партии, разборы и варианты останутся на устройстве." :
              "Выберите свои ники из загруженных партий. Связь хранится только на этом компьютере."
        color: Style.secondary; wrapMode: Text.Wrap
        font.pixelSize: 13
    }
    Repeater {
        model: ["chess", "lichess"]
        delegate: RowLayout {
            id: row
            required property string modelData
            required property int index
            readonly property bool first: index === 0
            readonly property var roster: first ? pop.chess : pop.lichess
            visible: !pop.removing
            Layout.fillWidth: true
            spacing: 9
            Image {
                source: Style.image(row.first ? "br" : "bn")
                sourceSize: Qt.size(48,48)
                Layout.preferredHeight: 25; Layout.preferredWidth: 25
            }
            LabelText {
                Layout.preferredWidth: 81
                text: row.first ? "Chess.com" : "Lichess"
                font.weight: Font.DemiBold
                font.pixelSize: 14
            }
            AccountPicker {
                objectName: row.first ? "myChess" : "myLichess"
                visible: !!row.roster.length
                Layout.fillWidth: true
                Layout.minimumWidth: 136
                implicitWidth: 185
                accounts: row.roster
                selectedKey: row.first ? pop.first : pop.second
                emptyLabel: "Выберите ник"
                onPicked: key => { if (row.first) pop.first = key; else pop.second = key }
            }
            ActionButton {
                visible: !row.roster.length
                Layout.fillWidth: true
                text: "Загрузить партии"
                tone: "outline"
                compact: true
                symbol: "download"
                onClicked: { pop.close(); pop.loadRequested(row.modelData) }
            }
        }
    }
    Rectangle {
        Layout.fillWidth: true
        implicitHeight: summary.implicitHeight + 22
        radius: 9
        color: pop.removing ? Style.peach : Style.hint
        LabelText {
            id: summary
            anchors.centerIn: parent
            width: parent.width - 24
            text: pop.removing ? "Chess.com · " + pop.linked.chess?.slice(6) + "\nLichess · " + pop.linked.lichess?.slice(8) :
                  pop.a && pop.b ? "Мои партии  ·  " + (pop.a.count + pop.b.count) + "\n" +
                    pop.a.name + "  (" + pop.a.count + ")   +   " + pop.b.name + "  (" + pop.b.count + ")" :
                  "Статистика площадок остаётся раздельной до подтверждения."
            color: pop.removing ? Style.warn : Style.accent
            font.pixelSize: 13; font.weight: Font.DemiBold
            wrapMode: Text.Wrap
        }
    }
    RowLayout {
        Layout.fillWidth: true
        ActionButton {
            objectName: "unlinkAccounts"
            visible: pop.connected && !pop.removing
            tone: "alert"
            compact: true
            text: "Снять связь"
            onClicked: pop.removing = true
        }
        Item { Layout.fillWidth: true }
        ActionButton {
            objectName: "cancelAccounts"
            text: "Отмена"
            onClicked: { if (pop.removing) pop.removing = false; else pop.close() }
        }
        ActionButton {
            objectName: "saveAccounts"
            enabled: pop.removing || (!!pop.a && !!pop.b)
            text: pop.removing ? "Снять связь" : pop.connected ? "Сохранить" : "Связать"
            tone: pop.removing ? "danger" : "primary"
            onClicked: {
                if (pop.removing ? pop.lab.unlinkAccounts() : pop.lab.linkAccounts(pop.first, pop.second))
                    pop.close()
            }
        }
    }
}
