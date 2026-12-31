pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

ColumnLayout {
    id: page
    required property var lab
    required property var desk
    readonly property bool repeats: insight.view.tab === "repeats"
    readonly property bool previewing: repeats && width >= 1120 && height >= 410 && insight.view.count > 0
    signal archive()
    signal filtersRequested()
    readonly property var insight: lab.insights
    readonly property var stats: lab.stats
    readonly property var filters: lab.filters
    readonly property bool slim: width < 910
    readonly property bool small: width < 895
    readonly property bool dialogOpen: method.visible || events.dialogOpen
    readonly property bool showingExamples: slim && showList
    readonly property var tabs: ["loss", "period", "reached", "mates", "categories", "repeats"]
    readonly property var names: ["Потери", "Периоды", "Преимущество", "Матовые линии", "Категории", "Повторения"]
    readonly property int pending: stats.size - stats.complete
    property bool showList: false
    spacing: small ? 7 : 12

    function restore(index = lab.origin.index) {
        showList = true
        Qt.callLater(samples.restore, index)
    }
    function choose(index) {
        insight.switchTab(tabs[index])
        showList = false
        chart.resetScroll()
        categories.resetScroll()
    }
    function toggleExamples() {
        showList = !showList
        if (showList) samples.focusFirst()
        else swap.forceActiveFocus()
    }
    Keys.onEscapePressed: event => {
        if (previewing && preview.back()) return
        if (showingExamples) toggleExamples()
        else event.accepted = false
    }
    Keys.onLeftPressed: event => {
        if (previewing && preview.pos.preview) preview.step(-1)
        else event.accepted = false
    }
    Keys.onRightPressed: event => {
        if (previewing && preview.pos.preview) preview.step(1)
        else event.accepted = false
    }
    RowLayout {
        Layout.fillWidth: true
        spacing: 5
        visible: page.stats.complete > 0
        Choice {
            id: tabChoice
            objectName: "topic"
            visible: page.small && !page.showingExamples
            Layout.fillWidth: true
            implicitWidth: 140
            model: page.names
            currentIndex: page.tabs.indexOf(page.insight.view.tab)
            onActivated: i => page.choose(i)
        }
        Repeater {
            model: page.small ? 0 : page.names.length
            delegate: ActionButton {
                required property int index
                visible: !page.showingExamples
                objectName: "topic_" + page.tabs[index]
                text: page.names[index]
                compact: page.width < 1160
                tone: page.insight.view.tab === page.tabs[index] ? "primary" : "ghost"
                Accessible.checked: page.insight.view.tab === page.tabs[index]
                onClicked: page.choose(index)
            }
        }
        ActionButton {
            id: swap
            objectName: "swapExamples"
            visible: page.slim
            enabled: !page.repeats || page.insight.view.count > 0 || page.showingExamples
            compact: true
            tone: "primary"
            symbol: page.showingExamples ? "back" : ""
            text: page.showingExamples ? "К сводке" : "К примерам  ·  " + page.insight.view.count
            onClicked: page.toggleExamples()
        }
        Item { Layout.fillWidth: true; visible: !page.small || page.showingExamples }
        ActionButton {
            visible: page.pending > 0 && !page.small && !page.slim
            objectName: "missingReports"
            text: "Открыть " + page.pending + " без отчёта"
            compact: true; tone: "outline"
            onClicked: { page.lab.selectUnreviewed(); page.archive() }
        }
        ActionButton {
            objectName: "methodOpen"
            text: page.width > 1090 ? "Как считаем" : ""
            tip: "Как считаем показатели"
            compact: true; symbol: "help"
            onClicked: method.open()
        }
    }
    ActionButton {
        visible: page.slim && page.pending > 0 && page.stats.complete > 0 && !page.showingExamples &&
                 (!page.repeats || page.height >= 320)
        text: "Открыть " + page.pending + " без отчёта"
        tone: "outline"; compact: true
        onClicked: { page.lab.selectUnreviewed(); page.archive() }
    }
    RowLayout {
        visible: page.stats.complete > 0
        Layout.fillWidth: true; Layout.fillHeight: true
        spacing: 15
        StatsSummary {
            id: chart
            lab: page.lab
            visible: !page.showingExamples && !page.repeats && page.insight.view.tab !== "categories"
            Layout.fillHeight: true; Layout.fillWidth: true
            Layout.preferredWidth: page.width * 0.53
            onChosen: page.showList = false
            onFiltersRequested: page.filtersRequested()
        }
        CategoryTable {
            id: categories
            lab: page.lab
            visible: !page.showingExamples && page.insight.view.tab === "categories"
            Layout.fillHeight: true; Layout.fillWidth: true
            Layout.preferredWidth: page.width * 0.53
        }
        RepeatTable {
            id: events
            lab: page.lab
            visible: !page.showingExamples && page.repeats
            Layout.fillHeight: true; Layout.fillWidth: true
            Layout.preferredWidth: page.width * (page.previewing ? 0.28 : 0.46)
            onShowExamples: {
                if (page.slim) page.showList = true
                samples.focusFirst()
            }
            onFiltersRequested: page.filtersRequested()
        }
        RepeatPreview {
            id: preview
            model: page.desk.repetition
            lab: page.lab
            visible: page.previewing
            Layout.fillHeight: true; Layout.fillWidth: true
            Layout.preferredWidth: page.width * 0.35
        }
        ExampleList {
            id: samples
            lab: page.lab
            preview: page.previewing ? page.desk.repetition : null
            visible: (!page.slim || page.showList) && (!page.repeats || page.insight.view.count > 0)
            Layout.fillWidth: true; Layout.fillHeight: true
            Layout.preferredWidth: page.width * (page.previewing ? 0.37 : page.repeats ? 0.54 : 0.47)
        }
    }
    Rectangle {
        Layout.fillWidth: true; Layout.fillHeight: true
        visible: !page.stats.complete
        radius: 14; color: Style.paper
        ColumnLayout {
            anchors.centerIn: parent
            width: Math.min(490, parent.width - 30)
            spacing: 10
            LabelText {
                Layout.fillWidth: true
                horizontalAlignment: Text.AlignHCenter; wrapMode: Text.Wrap
                font.pixelSize: 18; font.weight: Font.Bold
                text: page.lab.status.busy ? "Читаем отчёты…" : "Нет завершённых отчётов"
            }
            LabelText {
                Layout.fillWidth: true
                visible: !page.lab.status.busy
                wrapMode: Text.Wrap; color: Style.secondary; horizontalAlignment: Text.AlignHCenter
                text: page.pending ? "Откройте партии без отчёта в архиве. Они будут отмечены для разбора. Перед запуском вы сможете проверить очередь." :
                      "Проверьте исходные PGN или измените фильтры."
            }
            RowLayout {
                Layout.alignment: Qt.AlignHCenter
                visible: !page.lab.status.busy
                ActionButton {
                    text: page.width < 540 ? "Фильтры" : "Изменить профиль"
                    tone: "outline"
                    onClicked: page.filtersRequested()
                }
                ActionButton {
                    objectName: "prepareReports"
                    text: page.pending ? "Открыть " + page.pending + " без отчёта" : "Открыть архив"
                    tone: "primary"
                    onClicked: { if (page.pending) page.lab.selectUnreviewed(); page.archive() }
                }
            }
        }
    }
    PanelPopup {
        id: method
        parent: Overlay.overlay
        title: "Как считаем показатели"
        component Paragraph: LabelText {
            Layout.fillWidth: true
            wrapMode: Text.Wrap; lineHeight: 1.16
        }
        Paragraph {
            text: page.filters.profiles.find(row => row.key === page.filters.profile)?.label || ""
            color: Style.accent; font.weight: Font.DemiBold
        }
        Paragraph {
            text: "Для каждой партии берём один завершённый отчёт этого профиля. Учитываем только сыгранные ходы выбранного игрока. Демопартия и варианты не входят в выборку."
        }
        Paragraph {
            text: "Ожидаемый результат — вероятность победы плюс половина вероятности ничьей по WDL. Потеря — снижение результата после хода в процентных пунктах. У лучшего хода движка и при росте оценки потеря равна нулю."
        }
        Paragraph {
            text: "В доле потерь числитель содержит ходы строго выше порога, знаменатель — все ходы с числом. По ним же считаем медиану. Матовые линии и пропуски исключаем. Отсутствие часов само по себе не мешает расчёту."
        }
        Paragraph {
            text: "В «Категориях» верхнее число показывает, какая часть разобранных ходов получила оценку. Выберите категории, чтобы узнать их долю среди оценённых ходов, включая матовые и вынужденные. Предварительные, спорные и другие ходы без категории видны отдельно. Порог на вкладке «Потери» на метки не влияет."
        }
        Paragraph {
            text: "В списке примеров можно выбрать мотив. Проверяем его по сохранённой линии. «Взятие» подтверждает сам ход. Для «Потери материала» дополнительно проверяем размен и отсутствие немедленного ответного взятия. Фильтр примеров не меняет доли в сводке."
        }
        Paragraph {
            text: "В «Повторениях» каждый ход входит в одно событие. Числа вверху учитывают стадию и выбранные категории до фильтра повторов. Для повторения нужны хотя бы две разные партии. Строку без подтверждённого мотива при этом скрываем. В одной партии могут быть разные события."
        }
        Paragraph {
            text: "Для преимущества берём первую нефинальную позицию, достигшую порога со стороны игрока. В режиме «По партиям» показываем по первому примеру в текущей сортировке. На показатели это не влияет."
        }
    }
}
