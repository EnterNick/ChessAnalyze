pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

Rectangle {
    id: card
    required property var lab
    readonly property var insight: lab.insights
    readonly property var view: insight.view
    readonly property var dataSet: lab.stats
    readonly property var filters: lab.filters
    readonly property var total: dataSet.total
    readonly property bool small: width < 525
    readonly property bool median: view.metric === "median"
    readonly property bool periods: view.tab === "period"
    readonly property bool enough: dataSet.months.length > 1
    readonly property bool compare: periods && view.rows.length === 2 && view.rows.every(row => row.n > 0)
    readonly property var thresholds: [0,1,2,3,5,10,15,20,25,30,40,50,75,100]
    readonly property var targets: [50,60,65,70,75,80,85,90,95,99,100]
    readonly property var sections: ["stage", "color", "time", "clock", "month", "platform"]
    signal chosen()
    signal filtersRequested()
    color: Style.paper
    radius: 14

    function headline() {
        if (view.tab === "reached") return String(dataSet.reached.games)
        if (view.tab === "mates") return String(dataSet.mateCount)
        if (periods) {
            if (!compare) return "Нет данных"
            const first = view.rows[0]
            const last = view.rows[1]
            const change = median ? last.median - first.median : 100 * (last.above / last.n - first.above / first.n)
            return (change > 0 ? "+" : "") + Style.number(change) + " п.п."
        }
        if (!total.n) return "Нет данных"
        return median ? Style.number(total.median) + " п.п." : Style.percent(total.share)
    }
    function subtitle() {
        if (view.tab === "reached") return "из " + dataSet.complete + " разобранных партий"
        if (view.tab === "mates") return "из " + total.total + " ходов игрока"
        if (periods) return compare ? (median ? "Изменение медианы" : "Изменение доли") +
            " во втором периоде" : "Для сравнения нужны оценки в обоих периодах"
        return median ? "Медиана по оценённым ходам · " + total.n :
            total.above + " из " + total.n + " оценённых ходов"
    }
    function resetScroll() { scroll.contentY = 0 }

    Flickable {
        id: scroll
        objectName: "summaryScroll"
        anchors.fill: parent
        anchors.margins: card.small ? 10 : 18
        anchors.rightMargin: card.small ? 5 : 10
        clip: true
        contentWidth: width
        contentHeight: body.implicitHeight + 4
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar {}
        ColumnLayout {
            id: body
            width: parent.width - (card.small ? 5 : 8)
            spacing: card.small ? 8 : 12
            RowLayout {
                Layout.fillWidth: true
                spacing: 6
                TabPair {
                    objectName: "metric"
                    visible: card.view.numeric
                    Layout.fillWidth: true
                    Layout.maximumWidth: card.median ? 420 : 330
                    firstLabel: "Доля ходов"; secondLabel: "Медиана"
                    second: card.median
                    onSelected: second => card.insight.measure(second ? "median" : "share")
                }
                LabelText {
                    visible: !card.view.numeric
                    Layout.fillWidth: true
                    text: card.view.tab === "mates" ? "Матовые линии" : "Ожидаемый результат от"
                    font.pixelSize: card.small ? 15 : 17; font.weight: Font.Bold
                }
                Item { Layout.fillWidth: true; visible: card.view.numeric && !card.small }
                LabelText { text: "свыше"; visible: threshold.visible; font.pixelSize: 13 }
                Choice {
                    id: threshold
                    objectName: "threshold"
                    visible: card.view.numeric && !card.median
                    implicitWidth: 98
                    readonly property var values: card.thresholds.includes(card.filters.threshold) ?
                        card.thresholds : card.thresholds.concat([card.filters.threshold]).sort((a,b) => a - b)
                    model: values.map(n => n + " п.п.")
                    currentIndex: values.indexOf(card.filters.threshold)
                    Accessible.name: "Порог потери. " + currentText
                    onActivated: i => card.lab.limits(values[i], card.filters.advantage)
                }
                Choice {
                    objectName: "advantage"
                    visible: card.view.tab === "reached"
                    implicitWidth: 100
                    readonly property var values: card.targets.includes(card.filters.advantage) ?
                        card.targets : card.targets.concat([card.filters.advantage]).sort((a,b) => a - b)
                    model: values.map(n => n + "%")
                    currentIndex: values.indexOf(card.filters.advantage)
                    Accessible.name: "Порог преимущества. " + currentText
                    onActivated: i => card.lab.limits(card.filters.threshold, values[i])
                }
            }
            RowLayout {
                visible: card.periods && card.enough
                Layout.fillWidth: true
                LabelText { text: "Начало второго периода"; Layout.fillWidth: true; font.pixelSize: 13 }
                Choice {
                    objectName: "split"
                    implicitWidth: 130
                    model: card.dataSet.months.slice(1)
                    currentIndex: model.indexOf(card.filters.split)
                    onActivated: i => card.lab.setFilter("split", model[i])
                }
            }
            RowLayout {
                visible: !card.periods || card.enough
                Layout.fillWidth: true
                spacing: 15
                LabelText {
                    objectName: "metricValue"
                    text: card.headline()
                    color: Style.accent
                    font.pixelSize: card.small || text.length > 9 ? 25 : 35
                    font.weight: Font.Bold
                }
                LabelText {
                    Layout.fillWidth: true
                    text: card.subtitle()
                    font.pixelSize: card.small ? 13 : 14
                    wrapMode: Text.Wrap
                }
            }
            LabelText {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                font.pixelSize: 13; color: Style.secondary
                text: {
                    if (card.periods) return card.enough ?
                        "Месяц разделения входит во второй период. Партии без даты исключены." :
                        "Нужны партии хотя бы за два месяца. Расширьте диапазон дат или загрузите ещё один месяц в архив."
                    if (card.view.tab === "reached") return "В каждой партии учитываем первое достижение порога, включая позиции после хода соперника. Финальные позиции исключены."
                    if (card.view.tab === "mates") return "Матовые линии учитываются отдельно и не входят в долю потерь и медиану."
                    if (!card.total.n) return "Нет численных оценок. Матовые линии и пропуски показаны отдельно."
                    if (card.view.section === "clock" && card.dataSet.missingTime === card.total.total) return "Нет данных о времени перед ходами. Все оценки попали в группу «Без часов»."
                    return "Потеря измеряется в процентных пунктах ожидаемого результата. Только ходы " +
                           (card.filters.player === "@me" ? "связанных аккаунтов" :
                            card.filters.accounts.find(r => r.key === card.filters.player)?.label || "указанной стороны") + "."
                }
            }
            ActionButton {
                visible: card.periods && !card.enough
                text: "Изменить фильтры"
                tone: "outline"
                onClicked: card.filtersRequested()
            }
            Rectangle {
                visible: !card.periods || card.enough
                Layout.fillWidth: true; height: 1; color: Style.line
            }
            RowLayout {
                visible: !card.periods || card.enough
                Layout.fillWidth: true
                Choice {
                    objectName: "breakdown"
                    visible: card.view.tab === "loss"
                    Layout.preferredWidth: 192
                    implicitWidth: 180
                    model: ["Стадия партии", "Цвет фигур", "Контроль времени", "Остаток времени", "Месяц", "Площадка"]
                    currentIndex: card.sections.indexOf(card.view.section)
                    Accessible.name: "Сравнить группы. " + currentText
                    onActivated: i => card.insight.breakdown(card.sections[i])
                }
                LabelText {
                    visible: card.view.tab !== "loss"
                    text: card.periods ? "Два периода" : card.view.tab === "mates" ? "Тип линии" : "Результат партии"
                    font.weight: Font.DemiBold
                }
                Item { Layout.fillWidth: true }
                LabelText {
                    color: Style.secondary; font.pixelSize: 12
                    text: !card.view.numeric ? (card.view.tab === "reached" ? "Партий" : "Ходов") :
                        card.median ? "Медиана, п.п." : "Доля  ·  0–100%"
                }
            }
            MeasureTable {
                Layout.fillWidth: true
                visible: !card.periods || card.enough
                view: card.view
                onSelected: key => { card.insight.select(key); card.chosen() }
            }
            LabelText {
                visible: card.view.numeric
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                color: Style.secondary; font.pixelSize: 12
                text: "Во всей выборке   ·   Матовые линии " + card.dataSet.mateCount +
                      "   ·   Без оценки " + card.dataSet.missing + "   ·   Без часов " + card.dataSet.missingTime
            }
        }
    }
}
