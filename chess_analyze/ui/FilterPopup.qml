pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts

PanelPopup {
    id: pop
    required property var lab
    readonly property var filters: lab.filters
    title: "Фильтры по архиву"
    preferredWidth: 570
    onOpened: opponent.text = filters.opponent
    GridLayout {
        columns: 2
        columnSpacing: 12; rowSpacing: 8
        Layout.fillWidth: true
        LabelText { text: "Игрок" }
        AccountPicker {
            objectName: "filterPlayer"
            Layout.fillWidth: true
            Layout.minimumWidth: 180
            implicitWidth: 220
            accounts: pop.filters.players
            selectedKey: pop.filters.player
            onPicked: key => pop.lab.setFilter("player", key)
        }
        LabelText { text: "Площадка" }
        Choice {
            objectName: "filterSite"
            Layout.fillWidth: true
            readonly property var keys: pop.filters.player === "@me" ? ["","chess","lichess"] : ["","chess","lichess","local"]
            model: keys.map(k => ({"chess":"Chess.com","lichess":"Lichess","local":"Локальные PGN"})[k] || "Все площадки")
            currentIndex: keys.indexOf(pop.filters.platform)
            onActivated: i => pop.lab.setFilter("platform", keys[i])
        }
        LabelText { text: "С месяца" }
        Choice {
            objectName: "filterFrom"; Layout.fillWidth: true
            model: ["Любой"].concat(pop.filters.months)
            currentIndex: pop.filters.first ? model.indexOf(pop.filters.first) : 0
            onActivated: i => pop.lab.setFilter("first", i ? model[i] : "")
        }
        LabelText { text: "По месяц" }
        Choice {
            objectName: "filterUntil"; Layout.fillWidth: true
            model: ["Любой"].concat(pop.filters.months)
            currentIndex: pop.filters.last ? model.indexOf(pop.filters.last) : 0
            onActivated: i => pop.lab.setFilter("last", i ? model[i] : "")
        }
        LabelText { text: "Цвет" }
        Choice {
            objectName: "filterSide"; Layout.fillWidth: true
            readonly property var keys: ["","w","b"]
            model: ["Оба цвета","Белые","Чёрные"]
            currentIndex: keys.indexOf(pop.filters.side)
            onActivated: i => pop.lab.setFilter("side", keys[i])
        }
        LabelText { text: "Соперник" }
        Field {
            id: opponent
            objectName: "filterOpponent"
            Layout.fillWidth: true
            implicitWidth: 200; implicitHeight: 36
            placeholderText: "Часть имени"
            onTextEdited: delay.restart()
            onAccepted: { delay.stop(); pop.lab.setFilter("opponent", text); pop.close() }
            Timer { id: delay; interval: 260; onTriggered: pop.lab.setFilter("opponent", opponent.text) }
        }
        LabelText { text: "Результат" }
        Choice {
            objectName: "filterResult"; Layout.fillWidth: true
            readonly property var keys: ["","win","draw","loss"]
            model: ["Все исходы","Победы","Ничьи","Поражения"]
            currentIndex: keys.indexOf(pop.filters.result)
            onActivated: i => pop.lab.setFilter("result", keys[i])
        }
        LabelText { text: "Контроль" }
        Choice {
            objectName: "filterTime"; Layout.fillWidth: true
            implicitWidth: 210
            model: [{key:"",label:"Все контроли"}].concat(pop.filters.controls)
            textRole: "label"
            currentIndex: model.findIndex(t => t.key === pop.filters.control)
            onActivated: i => pop.lab.setFilter("control", model[i].key)
        }
    }
    LabelText { text: "Версия отчётов для статистики и дерева"; font.weight: Font.DemiBold }
    Choice {
        objectName: "filterProfile"
        Layout.fillWidth: true
        implicitWidth: 300
        textRole: "label"
        model: pop.filters.profiles
        currentIndex: model.findIndex(p => p.key === pop.filters.profile)
        displayText: count ? currentText : "Нет завершённых отчётов"
        enabled: count > 0
        onActivated: i => pop.lab.setFilter("profile", model[i].key)
    }
    LabelText {
        Layout.fillWidth: true
        wrapMode: Text.Wrap
        text: "Месяц в UTC. Для Chess.com учитывается окончание партии, для Lichess — начало. Сторону для локального PGN можно задать в архиве."
        font.pixelSize: 12; color: Style.secondary
    }
    RowLayout {
        Layout.fillWidth: true
        ActionButton {
            objectName: "resetFilters"
            text: "Сбросить"
            onClicked: { delay.stop(); opponent.clear(); pop.lab.reset() }
        }
        Item { Layout.fillWidth: true }
        ActionButton {
            objectName: "applyFilters"
            tone: "primary"
            text: "Показать  ·  " + pop.lab.status.matches
            onClicked: {
                delay.stop()
                if (pop.filters.opponent !== opponent.text.trim()) pop.lab.setFilter("opponent", opponent.text)
                pop.close()
            }
        }
    }
}
