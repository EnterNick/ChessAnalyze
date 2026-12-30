pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

ColumnLayout {
    id: space
    required property var desk
    required property int page
    signal configure()
    signal loadFile()
    signal loadMonths()
    signal selectRange(string site)
    signal archive()
    signal position()
    readonly property var lab: desk.lab
    readonly property var status: lab.status
    readonly property var filters: lab.filters
    readonly property bool dialogOpen: filtersDialog.visible || accounts.visible || details.visible || library.planning || book.promoting || statsPage.dialogOpen
    readonly property bool narrow: width < 790
    readonly property int count: [filters.first,filters.last,filters.side,filters.result,filters.opponent,filters.control,
                                  filters.player === "@me" ? "" : filters.platform].filter(v => !!v).length
    readonly property string title: ["","Архив","Статистика","Дебютное дерево"][page]
    readonly property var months: lab.stats.months
    readonly property string period: !months.length ? "" : months.length === 1 ? months[0] :
        months[0] + " – " + months[months.length-1]
    readonly property string profileLabel: filters.profiles.find(row => row.key === filters.profile)?.label || ""
    readonly property bool emptyFilter: status.total > 0 && !status.matches && count > 0
    readonly property bool needsSide: status.total > 0 && status.matches > 0 && !status.personal && !!filters.player
    function restore() {
        if (page === 2) statsPage.restore()
        else if (page === 1) library.restore(lab.origin.gameId)
        else if (lab.origin.kind === "positions") details.restore()
        else book.forceActiveFocus()
    }
    function restoreDeleted(index) {
        statsPage.restore(index)
    }
    function openArchive() {
        archive()
        library.showSelection()
    }
    readonly property string info: status.aggregating ? "Обновляем показатели…" :
                    status.busy ? "Индексируем партии  " + status.done + " / " + status.total :
                    !status.total ? "На устройстве пока нет партий" : status.error ||
                    (status.dirty ? "Архив изменился. Обновите выборку" :
                    (page === 2 && !narrow && heading.width < 300 ? "Партии " + status.complete + "/" + status.personal :
                     "Разобрано " + status.complete + " из " + status.personal + " партий") +
                    (page === 2 && period ? "  ·  " + period : "") +
                    (status.invalid ? "  ·  Не прочитано " + status.invalid : ""))
    spacing: narrow ? 9 : 14
    AccountsPopup {
        id: accounts
        parent: Overlay.overlay
        lab: space.lab
        onLoadRequested: site => space.selectRange(site)
    }
    FilterPopup { id: filtersDialog; parent: Overlay.overlay; lab: space.lab }
    DetailsPopup { id: details; parent: Overlay.overlay; lab: space.lab }
    Connections {
        target: space.lab
        function onShowDetails() { details.open() }
        function onOpened() { details.close() }
    }
    RowLayout {
        Layout.fillWidth: true
        spacing: 9
        ColumnLayout {
            id: heading
            visible: !space.narrow
            Layout.fillWidth: true
            Layout.minimumWidth: 196
            spacing: 1
            LabelText {
                text: space.title
                Layout.fillWidth: true
                font.pixelSize: 22; font.weight: Font.Bold
            }
            LabelText {
                text: space.info
                Layout.fillWidth: true
                color: space.status.error ? Style.warn : Style.secondary
                font.pixelSize: 12
            }
        }
        AccountPicker {
            id: player
            objectName: "labPlayer"
            Layout.preferredWidth: space.narrow || space.width < 1130 ? 190 : 228
            Layout.fillWidth: space.narrow
            Layout.minimumWidth: 132
            implicitWidth: 180
            accounts: space.filters.players
            selectedKey: space.filters.player
            onPicked: key => space.lab.setFilter("player", key)
        }
        ActionButton {
            objectName: "accountsOpen"
            symbol: "person"
            text: space.width > 1180 || (space.width > 600 && space.narrow) ? "Мои аккаунты" : ""
            tip: "Мои аккаунты"
            tone: space.filters.player === "@me" ? "accent" : "outline"
            onClicked: accounts.open()
        }
        Choice {
            id: profile
            objectName: "labProfile"
            Accessible.name: "Профиль отчёта. " + currentText
            visible: space.width > 1040 && count > 0
            Layout.preferredWidth: Math.min(367,space.width * 0.255)
            implicitWidth: 230
            textRole: "label"
            model: space.filters.profiles
            currentIndex: model.findIndex(p => p.key === space.filters.profile)
            displayText: width < 380 ? currentText.split(" · ").slice(0,2).join(" · ") : currentText
            onActivated: i => space.lab.setFilter("profile", model[i].key)
            ToolTip.visible: hovered
            ToolTip.text: currentText
        }
        ActionButton {
            objectName: "filtersOpen"
            symbol: "tune"; tone: space.count ? "accent" : "outline"
            text: (space.narrow ? "Фильтры" : "По архиву") + (space.count ? "  ·  " + space.count : "")
            onClicked: filtersDialog.open()
        }
        ActionButton {
            objectName: "indexRefresh"
            symbol: "refresh"; tone: space.status.dirty && !space.status.busy ? "primary" : "outline"
            tip: "Обновить выборку на устройстве"
            enabled: !space.status.busy
            onClicked: space.lab.refresh()
        }
    }
    RowLayout {
        visible: space.filters.player === "@me"
        Layout.fillWidth: true
        spacing: 6
        Repeater {
            model: [{key:"",label:"Обе площадки"}, {key:"chess",label:"Chess.com"}, {key:"lichess",label:"Lichess"}]
            delegate: ActionButton {
                required property var modelData
                objectName: "siteFilter_" + (modelData.key || "both")
                text: modelData.label
                compact: true
                checked: space.filters.platform === modelData.key
                tone: checked ? "primary" : "outline"
                onClicked: space.lab.setFilter("platform", modelData.key)
            }
        }
        LabelText {
            Layout.fillWidth: true
            visible: space.width >= 630
            font.pixelSize: 13
            color: Style.secondary
            text: space.filters.accounts.filter(r => r.key === space.filters.linked[r.site])
                  .map(r => r.label).join("   /   ")
        }
        Item { Layout.fillWidth: true; visible: space.width < 630 }
    }
    LabelText {
        Layout.fillWidth: true
        visible: space.narrow
        text: space.info; color: Style.secondary; font.pixelSize: 12
    }
    LabelText {
        Layout.fillWidth: true
        visible: space.page === 2 && !profile.visible && !!space.profileLabel && space.height > 550
        text: space.profileLabel; color: Style.secondary; font.pixelSize: 12
    }
    RowLayout {
        visible: space.count > 0
        Layout.fillWidth: true
        LabelText {
            Layout.fillWidth: true
            text: [space.filters.player === "@me" ? "" :
                   ({"chess":"Chess.com","lichess":"Lichess","local":"PGN"})[space.filters.platform] || "",
                   space.filters.first ? "с " + space.filters.first : "",
                   space.filters.last ? "по " + space.filters.last : "",
                   space.filters.side === "w" ? "Белые" : space.filters.side ? "Чёрные" : "",
                   ({win:"Победы",loss:"Поражения",draw:"Ничьи"})[space.filters.result] || "",
                   space.filters.opponent,space.filters.controls.find(c => c.key === space.filters.control)?.label]
                    .filter(x => x).join("  ·  ")
            color: Style.accent; font.pixelSize: space.narrow ? 12 : 13; font.weight: Font.DemiBold
            wrapMode: Text.Wrap
            maximumLineCount: 2
        }
        ActionButton { compact: true; text: "Сбросить"; symbol: "close"; onClicked: space.lab.reset() }
    }
    LibraryPage {
        id: library
        Layout.fillWidth: true; Layout.fillHeight: true
        visible: space.page === 1
        desk: space.desk
        onConfigure: space.configure()
        onLoadFile: space.loadFile()
        onLoadMonths: space.loadMonths()
    }
    BookPage {
        id: book
        enabled: !space.status.busy
        opacity: enabled ? 1 : 0.62
        Layout.fillWidth: true; Layout.fillHeight: true
        visible: space.page === 3 && space.status.personal > 0
        lab: space.lab
        onCurrentPosition: space.position()
    }
    StatsPage {
        id: statsPage
        desk: space.desk
        enabled: !space.status.busy
        opacity: enabled ? 1 : 0.62
        Layout.fillWidth: true; Layout.fillHeight: true
        visible: space.page === 2 && space.status.personal > 0
        lab: space.lab
        onArchive: space.openArchive()
        onFiltersRequested: filtersDialog.open()
    }
    Rectangle {
        Layout.fillWidth: true; Layout.fillHeight: true
        color: Style.paper; radius: 14
        visible: space.page > 1 && !space.status.personal
        Column {
            anchors.centerIn: parent
            width: Math.min(460, parent.width - 40)
            spacing: 14
            LabelText {
                width: parent.width; horizontalAlignment: Text.AlignHCenter
                text: !space.status.total ? "Добавьте партии в архив" : space.emptyFilter ? "Нет совпадений" :
                      space.needsSide ? "Укажите цвет фигур" : "Выберите игрока"
                font.pixelSize: 19; font.weight: Font.Bold
            }
            LabelText {
                width: parent.width; horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.Wrap; color: Style.secondary
                text: space.emptyFilter ? "Ни одна партия не соответствует выбранным фильтрам." :
                      space.needsSide ? "В этих PGN имена не указаны однозначно. Выберите свою сторону в архиве." :
                      space.status.total ? "Выберите ник для подсчёта личных показателей. Для партий без имени можно указать цвет в архиве." :
                        "Загрузите партии с Chess.com или Lichess либо откройте PGN. Демопартия в выборку не входит."
            }
            ActionButton {
                anchors.horizontalCenter: parent.horizontalCenter
                objectName: "resolveEmpty"
                text: !space.status.total ? "Добавить партии" : space.emptyFilter ? "Сбросить фильтры" :
                      space.needsSide || !space.filters.players.length ? "Указать сторону" : "Выбрать игрока"
                tone: "primary"
                onClicked: {
                    if (space.emptyFilter) space.lab.reset()
                    else if (!space.status.total || space.needsSide || !space.filters.players.length) space.openArchive()
                    else player.popup.open()
                }
            }
        }
    }
}
