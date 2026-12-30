pragma Singleton
import QtQuick

QtObject {
    readonly property color engine: "#335995"
    readonly property color ink: "#182e45"
    readonly property color secondary: "#53677b"
    readonly property color accent: "#006b63"
    readonly property color hover: "#00554e"
    readonly property color hint: "#e1f3ee"
    readonly property color paper: "#ffffff"
    readonly property color mist: "#f0f4f7"
    readonly property color line: "#dce4ec"
    readonly property color focus: "#2785a4"
    readonly property color warn: "#aa461d"
    readonly property color peach: "#fff0df"
    readonly property string family: "Noto Sans"
    function image(name) { return Qt.resolvedUrl("images/" + name + ".svg") }
    function prose(text) {
        return (text || "").replace(/(\d+\.+) /g, "$1\u00a0")
    }
    function share(value) {
        return value === undefined || value === null ? "—" : number(value).replace(/,00$/, "") + "%"
    }
    function number(value) {
        return value === undefined || value === null ? "—" : value.toFixed(2).replace(".", ",")
    }
    function percent(value) {
        return value === undefined || value === null ? "—" : value.toFixed(Number.isInteger(value) ? 0 : 1).replace(".", ",") + "%"
    }
    function count(value) {
        return value.toLocaleString(Qt.locale("ru_RU"), "f", 0)
    }
}
