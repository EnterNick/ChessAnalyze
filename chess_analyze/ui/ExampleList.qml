pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Layouts
import QtQuick.Controls.Basic

Rectangle {
    id: panel
    required property var lab
    readonly property var insights: lab.insights
    readonly property var view: insights.view
    readonly property var detail: insights.detail
    readonly property bool small: width < 500 || height < 400
    readonly property bool categories: view.tab === "categories"
    readonly property bool tiny: height < 300
    readonly property bool repeats: view.tab === "repeats"
    property var preview: null
    readonly property bool previewing: repeats && !!preview
    readonly property var position: previewing ? preview.state.position : ({})
    readonly property var grade: position.grade || ({})
    property real savedY: 0
    color: Style.paper
    radius: 14

    function loadPreview() {
        if (!previewing || !visible) return
        if (list.currentIndex < 0 && list.count) list.currentIndex = 0
        preview.load(list.currentIndex)
    }
    onPreviewingChanged: Qt.callLater(loadPreview)
    onVisibleChanged: Qt.callLater(loadPreview)
    onDetailChanged: if (previewing) Qt.callLater(loadPreview)
    function focusFirst() {
        if (list.currentIndex < 0 && list.count) list.currentIndex = 0
        list.forceActiveFocus(Qt.TabFocusReason)
    }
    function open(index) {
        if (index < 0 || !detail.rows[index]) return
        list.currentIndex = index
        savedY = list.contentY
        lab.openExample(index)
    }
    function restore(index) {
        if (index < 0 || index >= list.count) return
        list.forceLayout()
        list.currentIndex = index
        list.contentY = savedY
        list.positionViewAtIndex(index, ListView.Contain)
        list.forceActiveFocus(Qt.TabFocusReason)
    }
    function value(row) {
        if (row.error) return "Недоступно"
        if (view.tab === "reached") return Style.percent(row.expected)
        if (view.tab === "mates") return row.value
        if (categories || repeats) return row.grade.title || "Нет оценки"
        return Style.number(row.loss) + " п.п."
    }

    Connections {
        target: panel.insights
        function onChanged() {
            panel.savedY = 0
            list.currentIndex = -1
            list.positionViewAtBeginning()
        }
    }
    ColumnLayout {
        anchors.fill: parent
        anchors.margins: panel.small ? 10 : 18
        spacing: panel.tiny ? 4 : 9
        RowLayout {
            visible: panel.previewing && !!panel.position.ply
            Layout.fillWidth: true
            LabelText {
                text: panel.position.played || ""
                font.pixelSize: 17; font.weight: Font.Bold
            }
            GradeBadge { grade: panel.grade; size: 20 }
            LabelText {
                text: panel.grade.title || ""
                color: panel.grade.color || Style.ink
                Layout.fillWidth: true; font.weight: Font.DemiBold
            }
            ActionButton {
                objectName: "openRepeat"
                text: "Открыть разбор"
                compact: true; tone: "primary"
                onClicked: panel.open(list.currentIndex)
            }
        }
        LabelText {
            visible: panel.previewing && !!text
            text: Style.prose(panel.grade.text)
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            font.pixelSize: 13; lineHeight: 1.16
            maximumLineCount: panel.height > 480 ? 4 : 3
            Layout.minimumHeight: panel.height > 480 ? 44 : 39
            verticalAlignment: Text.AlignTop
            ToolTip.visible: explanationHover.hovered && truncated
            ToolTip.text: text
            HoverHandler { id: explanationHover }
        }
        Rectangle { visible: panel.previewing; Layout.fillWidth: true; height: 1; color: Style.line }
        RowLayout {
            Layout.fillWidth: true
            LabelText {
                Layout.fillWidth: true
                text: panel.repeats ? panel.view.current.title || "Примеры" : "Примеры" + (panel.view.key ? "  ·  " + panel.view.current.title : "")
                font.pixelSize: panel.small ? 15 : 18
                font.weight: Font.Bold
            }
            LabelText {
                text: (panel.view.grouped || panel.view.tab === "reached" ? "Партий " : "Ходов ") + panel.detail.count +
                      (panel.categories && panel.view.motif && !panel.view.grouped ? " из " + panel.view.current.total : "")
                color: Style.secondary; font.pixelSize: 13
            }
        }
        RowLayout {
            visible: panel.view.numeric && panel.view.metric === "share" && !!panel.view.key
            Layout.fillWidth: true
            spacing: 6
            ActionButton {
                objectName: "stat_" + panel.view.key + "/above"
                compact: true
                tone: panel.view.above ? "primary" : "outline"
                text: "Свыше " + panel.lab.filters.threshold + " п.п.  ·  " + (panel.view.current.above || 0)
                Accessible.checked: panel.view.above
                onClicked: panel.insights.subset(true)
            }
            ActionButton {
                objectName: "stat_" + panel.view.key
                compact: true
                tone: panel.view.above ? "outline" : "primary"
                text: "Оценённые  ·  " + (panel.view.current.n || 0)
                Accessible.checked: !panel.view.above
                onClicked: panel.insights.subset(false)
            }
            Item { Layout.fillWidth: true }
        }
        RowLayout {
            Layout.fillWidth: true
            visible: panel.detail.count > 0 || panel.categories
            spacing: 6
            ActionButton {
                objectName: "groupExamples"
                visible: panel.view.tab !== "reached"
                compact: true
                text: "По партиям"
                symbol: panel.view.grouped ? "check" : ""
                tone: panel.view.grouped ? "accent" : "outline"
                Accessible.checked: panel.view.grouped
                tip: "Первый пример каждой партии в текущей сортировке"
                onClicked: panel.insights.group(!panel.view.grouped)
            }
            LabelText {
                Layout.fillWidth: true
                text: panel.view.tab === "reached" ? "Первое достижение порога" :
                      panel.repeats ? "Сначала новые" : panel.view.grouped && !panel.small ? "По одному ходу" : ""
                font.pixelSize: 12; color: Style.secondary
            }
            Choice {
                objectName: "exampleMotif"
                visible: panel.categories
                implicitWidth: 194
                implicitHeight: 32
                model: ["Все пояснения"].concat(panel.view.motifs.map(m => m.name))
                currentIndex: panel.view.motifs.findIndex(m => m.key === panel.view.motif) + 1
                Accessible.name: "Фильтр примеров. " + currentText
                onActivated: i => panel.insights.filterMotif(i ? panel.view.motifs[i - 1].key : "")
            }
            Choice {
                objectName: "exampleOrder"
                visible: panel.view.numeric
                implicitWidth: 162
                implicitHeight: 32
                model: ["Сначала крупные", "Сначала новые"]
                Accessible.name: "Порядок примеров. " + currentText
                currentIndex: panel.view.recent ? 1 : 0
                onActivated: i => panel.insights.byDate(i === 1)
            }
            LabelText {
                visible: !panel.view.numeric && !panel.categories && !panel.repeats
                text: panel.view.tab === "reached" ? "Ожидание" : "Оценка белых"
                color: Style.secondary; font.pixelSize: 12
            }
        }
        Rectangle { Layout.fillWidth: true; height: 1; color: Style.line }
        ListView {
            id: list
            objectName: "exampleList"
            Layout.fillWidth: true; Layout.fillHeight: true
            clip: true
            activeFocusOnTab: true
            keyNavigationEnabled: true
            Keys.onReturnPressed: panel.open(currentIndex)
            Keys.onEnterPressed: panel.open(currentIndex)
            Keys.onSpacePressed: panel.open(currentIndex)
            Keys.onDownPressed: event => {
                if (currentIndex === count - 1 && count < panel.detail.count) {
                    const last = count
                    panel.insights.more()
                    currentIndex = last
                    positionViewAtIndex(last, ListView.Contain)
                } else event.accepted = false
            }
            highlightMoveDuration: 0
            boundsBehavior: Flickable.StopAtBounds
            model: panel.detail.rows
            currentIndex: -1
            onCurrentIndexChanged: if (panel.previewing) Qt.callLater(panel.loadPreview)
            ScrollBar.vertical: ScrollBar {}
            delegate: ItemDelegate {
                id: item
                objectName: "source_" + index
                required property int index
                required property var modelData
                readonly property bool chosen: ListView.isCurrentItem
                width: list.width - 8
                height: panel.small ? 56 : 64
                leftPadding: 9; rightPadding: 8
                focusPolicy: Qt.NoFocus
                Accessible.name: [modelData.site, modelData.move, modelData.opponent, modelData.date, modelData.color,
                                  panel.value(modelData), modelData.error].join(" ")
                onClicked: {
                    if (panel.previewing) {
                        list.currentIndex = index
                        list.forceActiveFocus(Qt.MouseFocusReason)
                    } else panel.open(index)
                }
                HoverHandler { cursorShape: Qt.PointingHandCursor }
                background: Rectangle {
                    color: item.chosen ? Style.hint : item.hovered ? "#f2f7f9" : Style.paper
                    radius: 7
                    border.color: list.activeFocus && item.chosen ? Style.focus : "transparent"
                    border.width: 2
                    Rectangle {
                        anchors.bottom: parent.bottom
                        width: parent.width; height: 1
                        visible: !item.chosen; color: Style.line
                    }
                }
                contentItem: RowLayout {
                    spacing: panel.small ? 5 : 12
                    ColumnLayout {
                        spacing: 3
                        Layout.fillWidth: true
                        RowLayout {
                            Layout.fillWidth: true
                            LabelText {
                                text: item.modelData.move
                                font.weight: Font.Bold
                            }
                            LabelText {
                                Layout.fillWidth: true
                                text: item.modelData.opponent
                                font.pixelSize: 13; color: Style.secondary
                            }
                        }
                        LabelText {
                            Layout.fillWidth: true
                            text: item.modelData.error || [item.modelData.site, item.modelData.date, item.modelData.color,
                                item.modelData.result, panel.small ? "" : item.modelData.time].filter(x => x).join("  ·  ")
                            font.pixelSize: 12
                            color: item.modelData.error ? Style.warn : Style.secondary
                        }
                    }
                    ColumnLayout {
                        spacing: 3
                        LabelText {
                            Layout.alignment: Qt.AlignRight
                            text: panel.value(item.modelData)
                            font.weight: Font.DemiBold
                            font.pixelSize: panel.small ? 13 : 14
                            color: item.modelData.error || (panel.view.numeric && item.modelData.loss > panel.lab.filters.threshold) ?
                                   Style.warn : (panel.repeats || panel.categories) ? item.modelData.grade.color || Style.ink : Style.ink
                        }
                        LabelText {
                            Layout.alignment: Qt.AlignRight
                            visible: !!text
                            text: panel.view.tab === "mates" ? item.modelData.mate :
                                  (panel.repeats || panel.categories) && item.modelData.loss !== null ?
                                  Style.number(item.modelData.loss) + " п.п." :
                                  panel.view.section === "clock" && panel.view.tab === "loss" ?
                                  item.modelData.timeBefore || "Без часов" : ""
                            font.pixelSize: 12; color: Style.secondary
                        }
                    }
                    Image { visible: !panel.previewing; source: Style.image("next"); sourceSize: Qt.size(14,14) }
                }
            }
            footer: ActionButton {
                objectName: "moreExamples"
                visible: list.count < panel.detail.count
                height: visible ? 40 : 0
                tone: "accent"
                text: "Показать ещё  ·  " + list.count + " из " + panel.detail.count
                onClicked: {
                    const y = list.contentY
                    const index = list.currentIndex
                    panel.insights.more()
                    list.currentIndex = index
                    list.contentY = y
                }
            }
        }
        ColumnLayout {
            visible: !panel.detail.count && !panel.lab.status.busy
            Layout.fillWidth: true
            spacing: 9
            LabelText {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                horizontalAlignment: Text.AlignHCenter
                text: panel.repeats ? "Выберите событие в сводке" : panel.view.numeric && panel.view.current.n ? "Ни один ход не превысил порог" :
                      panel.view.numeric ? "Нет данных для расчёта" :
                      panel.categories && panel.view.scanning ? "Проверяем варианты в сохранённых отчётах…" :
                      panel.categories && panel.view.motif ? panel.view.scanError || "В выбранных ходах нет такого пояснения" :
                      panel.categories ? "По выбранным категориям нет ходов" :
                      panel.view.tab === "reached" ? "Нет партий с таким результатом" : "Таких матовых линий нет"
                font.weight: Font.DemiBold; color: Style.secondary
            }
            ActionButton {
                objectName: "showNumeric"
                Layout.alignment: Qt.AlignHCenter
                visible: panel.view.numeric && !!panel.view.current.n
                text: "Показать оценённые ходы"
                tone: "accent"
                onClicked: panel.insights.subset(false)
            }
        }
        Item { Layout.fillHeight: true; visible: !panel.detail.count }
    }
}
