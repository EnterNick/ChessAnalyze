pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

PanelPopup {
    id: range
    required property var desk
    readonly property var shelf: desk.shelf
    readonly property var state: shelf.state
    readonly property var batch: state.range
    readonly property var months: state.rangeMonths
    readonly property bool lichess: state.rangeSite === "lichess"
    readonly property bool ready: !!batch.ready
    readonly property bool retry: !!batch.retry
    signal saved(bool mark)
    title: ready ? "Проверка архива" : "Загрузка за период"
    canClose: !state.busy
    function setup() {
        player.text = state.rangePlayer
        begin.currentIndex = Math.max(0,months.indexOf(state.rangeMonth))
        end.currentIndex = begin.currentIndex
        restorePeriod()
        sync.checked = false
        mark.checked = true
        if (!player.text) player.forceActiveFocus()
    }
    onOpened: setup()
    onClosed: shelf.discardRange()
    function restorePeriod() {
        const previous = state.lastRange
        if (!previous.start || player.text.trim().toLowerCase() !== state.rangePlayer) return
        const first = months.indexOf(previous.start)
        const last = months.indexOf(previous.end)
        if (first >= 0 && last >= 0) {
            begin.currentIndex = first
            end.currentIndex = last
        }
    }
    function lookup() {
        if (state.busy || !player.text.trim()) return
        if (!lichess) begin.currentIndex = end.currentIndex = 0
        shelf.lookupMonths(player.text)
        range.contentItem.forceActiveFocus()
    }
    function submit() {
        if (ready) {
            const selectNew = !!batch.fresh && mark.checked
            if (shelf.commitRange()) {
                close()
                saved(selectNew)
            }
        } else if (retry) shelf.retryMonth()
        else {
            if (lichess) lookup()
            if (!state.error) shelf.requestRange(begin.currentText, end.currentText, sync.checked)
        }
    }

    TabPair {
        objectName: "rangeSites"
        Layout.fillWidth: true
        visible: !range.ready && !range.retry
        enabled: !range.state.busy
        firstLabel: "Chess.com"
        secondLabel: "Lichess"
        second: range.lichess
        onSelected: pick => {
            range.shelf.setRangeSite(pick ? "lichess" : "chess")
            range.setup()
        }
    }
    RowLayout {
        Layout.fillWidth: true
        visible: !range.ready && !range.retry
        Field {
            id: player
            objectName: "rangePlayer"
            Layout.fillWidth: true
            placeholderText: range.lichess ? "Ник на Lichess" : "Ник на Chess.com"
            Accessible.name: placeholderText
            enabled: !range.state.busy
            maximumLength: 128
            onAccepted: if (text.trim()) range.lichess ? range.submit() : range.lookup()
        }
        ActionButton {
            objectName: "rangeSearch"
            text: "Найти"
            visible: !range.lichess
            tone: "accent"; symbol: "search"
            enabled: !range.state.busy && !!player.text.trim()
            onClicked: range.lookup()
        }
    }
    LabelText {
        Layout.fillWidth: true
        text: range.state.error || (range.state.busy ?
                (range.batch.total ? "Проверено месяцев  " + range.batch.done + " / " + range.batch.total :
                                     "Загружаем список месяцев…") :
                range.ready ? (range.lichess ? "Lichess" : "Chess.com") + " · " + range.state.rangePlayer +
                               "   " + range.batch.start + " — " + range.batch.end :
                range.lichess ? "По месяцу начала партии в UTC. Сначала покажем, какие партии можно добавить." :
                range.months.length ? "По месяцу окончания партии в UTC. Можно выбрать один месяц." :
                range.state.notice || "Введите ник, чтобы получить список месяцев. Партии добавятся после подтверждения.")
        wrapMode: Text.Wrap
        color: range.state.error ? Style.warn : Style.secondary
    }
    RowLayout {
        visible: !range.ready && !range.retry && range.months.length > 0
        enabled: !range.state.busy
        Layout.fillWidth: true
        LabelText { text: "С" }
        Choice { id: begin; objectName: "rangeFirst"; Accessible.name: "С месяца"; Layout.fillWidth: true; model: range.months }
        LabelText { text: "по" }
        Choice { id: end; objectName: "rangeLast"; Accessible.name: "По месяц"; Layout.fillWidth: true; model: range.months }
        ActionButton {
            objectName: "repeatPeriod"
            visible: !!range.state.lastRange.start && player.text.trim().toLowerCase() === range.state.rangePlayer
            compact: true; tone: "outline"; symbol: "clock"
            tip: "Вернуть последний период этого игрока"
            onClicked: range.restorePeriod()
        }
    }
    CheckBox {
        id: sync
        visible: !range.lichess && !range.retry && !range.ready && range.months.length > 0
        enabled: !range.state.busy
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        text: "Проверить обновления загруженных месяцев"
        font.pixelSize: 12
    }
    BulkSummary { Layout.fillWidth: true; visible: range.ready; stats: range.batch }
    LabelText {
        visible: range.ready
        Layout.fillWidth: true
        wrapMode: Text.Wrap
        color: range.batch.conflicts ? Style.warn : Style.secondary
        font.pixelSize: 13
        text: !range.ready ? "" : [
            "Обновлений — " + range.batch.updates + ". Конфликтов — " + range.batch.conflicts + ".",
            range.batch.conflicts ? "При несовпадении истории останется старая запись." :
                "Сохранённые отчёты и варианты останутся на месте.",
            (range.batch.issues || []).join(" ")
        ].filter(s => s).join(" ")
    }
    CheckBox {
        id: mark
        objectName: "rangeSelectNew"
        Layout.fillWidth: true
        Layout.minimumWidth: 0
        visible: range.ready && !!range.batch.fresh
        text: "Отметить новые партии в архиве для разбора"
        font.pixelSize: 13
    }
    RowLayout {
        Layout.alignment: Qt.AlignRight
        ActionButton {
            objectName: "rangeCancel"
            text: range.state.busy ? "Остановить" : "Отмена"
            onClicked: range.state.busy ? range.shelf.cancel() : range.close()
        }
        ActionButton {
            objectName: "rangeSubmit"
            visible: !range.state.busy && range.months.length > 0
            text: range.ready ? "Сохранить" : range.retry ? "Повторить месяц" : "Проверить период"
            tone: "primary"
            enabled: range.ready || range.retry || (!!player.text.trim() &&
                     (range.lichess || player.text.trim().toLowerCase() === range.state.rangePlayer) &&
                     begin.currentIndex >= 0 && end.currentIndex >= 0)
            onClicked: range.submit()
        }
    }
}
