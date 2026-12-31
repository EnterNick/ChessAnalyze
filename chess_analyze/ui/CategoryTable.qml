pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

Rectangle {
    id: table
    required property var lab
    readonly property var insight: lab.insights
    readonly property var dataSet: lab.stats.categories
    readonly property var view: insight.view
    readonly property bool filtering: view.selected.length > 0 || !!view.motif
    readonly property var current: view.tab === "categories" ? view.current : ({})
    readonly property bool showCoverage: view.selected.length === 0
    readonly property bool statusesOnly: !showCoverage && !!current.statusesOnly
    readonly property bool small: width < 510 || height < 380
    color: Style.paper
    radius: 14

    function resetScroll() { scroll.contentY = 0 }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: table.small ? 10 : 16
        spacing: table.small ? 6 : 9
        RowLayout {
            Layout.fillWidth: true
            spacing: 10
            LabelText {
                objectName: "categoryShare"
                font.weight: Font.Bold
                font.pixelSize: table.small ? 23 : 29
                color: Style.accent
                text: table.showCoverage ? Style.share(table.dataSet.coverage) :
                      table.statusesOnly ? Style.count(table.current.total) : Style.share(table.current.share)
            }
            LabelText {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                font.pixelSize: table.small ? 12 : 14
                text: table.showCoverage ?
                    "С оценкой " + Style.count(table.dataSet.graded) + " из " +
                    Style.count(table.dataSet.graded + table.dataSet.excluded) + " ходов" :
                    table.statusesOnly ? "Выбранные статусы не входят в доли" :
                    Style.count(table.current.graded || 0) + " из " + Style.count(table.dataSet.graded) +
                    " ходов с категорией"
            }
            ActionButton {
                objectName: "clearCategories"
                compact: true
                tone: table.filtering ? "accent" : "outline"
                enabled: table.filtering
                text: "Сбросить"
                onClicked: table.insight.select("")
            }
        }
        LabelText {
            visible: table.height >= 270 || !!table.view.motif
            Layout.fillWidth: true
            font.pixelSize: 12; color: Style.secondary
            wrapMode: Text.Wrap
            text: table.view.motif ?
                  "Примеры · " + table.view.motifs.find(m => m.key === table.view.motif)?.name + ". Доля по всем выбранным категориям." :
                  (table.dataSet.excluded ?
                   "Вне расчёта долей — " + Style.count(table.dataSet.excluded) +
                   (table.dataSet.provisional ? ", из них предварительных — " + Style.count(table.dataSet.provisional) : "") +
                   ". " : "Можно выбрать несколько строк. ") + "Доли считаются среди ходов с оценкой."
        }
        Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: Style.line }
        Flickable {
            id: scroll
            objectName: "categoryScroll"
            Layout.fillWidth: true; Layout.fillHeight: true
            clip: true
            contentWidth: width
            contentHeight: body.implicitHeight
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: ScrollBar {}
            Column {
                id: body
                width: scroll.width - 9
                spacing: 3
                Repeater {
                    model: table.dataSet.rows
                    delegate: ItemDelegate {
                        id: row
                        required property var modelData
                        readonly property bool chosen: table.view.selected.includes(modelData.key)
                        objectName: "category_" + modelData.key
                        width: body.width
                        height: Math.max(table.small ? 34 : 37, categoryTitle.implicitHeight + 8)
                        leftPadding: 8; rightPadding: 8; topPadding: 3; bottomPadding: 3
                        Accessible.role: Accessible.CheckBox
                        Accessible.name: modelData.title + " · " + modelData.total + " · " +
                                         (modelData.rated ? Style.share(modelData.share) : "вне расчёта")
                        Accessible.checked: chosen
                        onClicked: table.insight.select(modelData.key)
                        onVisualFocusChanged: if (visualFocus) {
                            if (y < scroll.contentY) scroll.contentY = y
                            else if (y + height > scroll.contentY + scroll.height)
                                scroll.contentY = y + height - scroll.height
                        }
                        HoverHandler { cursorShape: Qt.PointingHandCursor }
                        background: Rectangle {
                            radius: 7
                            color: row.chosen ? Style.hint : row.hovered ? "#f2f7f9" : Style.paper
                            border.color: row.visualFocus ? Style.focus : row.chosen ? Style.accent : "transparent"
                            border.width: row.visualFocus ? 2 : 1
                        }
                        contentItem: RowLayout {
                            spacing: table.small ? 6 : 10
                            Rectangle {
                                implicitWidth: 16; implicitHeight: 16; radius: 4
                                color: row.chosen ? Style.accent : Style.paper
                                border.color: row.chosen ? Style.accent : "#9caebd"
                                LabelText {
                                    anchors.centerIn: parent
                                    text: row.chosen ? "✓" : ""
                                    color: "white"; font.pixelSize: 13; font.weight: Font.Bold
                                }
                            }
                            GradeBadge { grade: row.modelData; size: 21 }
                            LabelText {
                                id: categoryTitle
                                objectName: "categoryTitle_" + row.modelData.key
                                Layout.preferredWidth: table.small ? 122 : 134
                                Layout.fillWidth: !shareBar.visible
                                text: row.modelData.title
                                wrapMode: Text.Wrap
                                elide: Text.ElideNone
                                font.pixelSize: table.small ? 13 : 14
                                font.weight: row.chosen ? Font.Bold : Font.DemiBold
                                color: row.modelData.rated ? Style.ink : Style.secondary
                            }
                            Item {
                                id: shareBar
                                Layout.fillWidth: true
                                visible: table.width >= 410 && row.modelData.rated
                                implicitHeight: 6
                                Rectangle {
                                    anchors.fill: parent; radius: 3
                                    color: "#e5ecf1"
                                    Rectangle {
                                        height: parent.height
                                        width: parent.width * (row.modelData.share || 0) / 100
                                        color: row.modelData.color
                                        radius: 3
                                    }
                                }
                            }
                            LabelText {
                                Layout.preferredWidth: table.small ? 54 : 67
                                horizontalAlignment: Text.AlignRight
                                text: Style.count(row.modelData.total)
                                font.pixelSize: table.small ? 13 : 14; font.weight: Font.DemiBold
                            }
                            LabelText {
                                Layout.preferredWidth: 56
                                horizontalAlignment: Text.AlignRight
                                text: Style.share(row.modelData.share)
                                font.pixelSize: 13; color: Style.secondary
                            }
                        }
                    }
                }
            }
        }
    }
}
