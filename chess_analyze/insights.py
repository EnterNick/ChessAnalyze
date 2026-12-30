"""Visible comparison and a stable, paged list of the positions behind it."""

from PySide6.QtCore import Property, QObject, Signal, Slot

from .analytics import PHASES, Repetitions
from .explanations import MOTIFS
from .grading import ERRORS, LABELS, badge
from .motifs import MotifIndex

PAGE = 100
BREAKDOWNS = ("stage", "color", "time", "clock", "month", "platform")
TABS = ("loss", "period", "reached", "mates", "categories", "repeats")
ERROR_OPTIONS = [badge(key) for key in LABELS if key in ERRORS]


class Examples:
    """Hold references to the original records even if the archive changes."""

    def __init__(self):
        self.label = ""
        self.sources = []
        self.shown = []
        self._rows = []
        self.grouped = False
        self.limit = PAGE
        self.games = 0
        self.unavailable = {}
        self.index = -1

    def load(self, label, sources, grouped=False):
        self.label = label
        self.sources = sources
        self.unavailable = {}
        self.group(grouped)

    def group(self, grouped):
        first = {}
        for source in self.sources:
            first.setdefault(source.game_id, source)
        self.games = len(first)
        self._rows = []
        self.grouped = grouped
        self.shown = list(first.values()) if grouped else self.sources
        self.limit = PAGE
        self.index = -1

    def select(self, index):
        self.index = index
        if index < self.limit:
            return False
        self.limit = (index // PAGE + 1) * PAGE
        return True

    def adjacent(self, step):
        index = self.index + step
        while 0 <= index < len(self.shown):
            if self.shown[index].game_id not in self.unavailable:
                return index
            index += step
        return -1

    def mark_unavailable(self, game_id, reason):
        self.unavailable[game_id] = reason
        for row in self._rows:
            if row["id"] == game_id:
                row["error"] = reason

    def detail(self):
        for source in self.shown[len(self._rows):self.limit]:
            self._rows.append(dict(source.row(), error=self.unavailable.get(source.game_id, "")))
        return {"label": self.label, "total": len(self.sources), "count": len(self.shown),
                "games": self.games, "grouped": self.grouped, "rows": self._rows}


class Insights(QObject):
    changed = Signal()
    rowsChanged = Signal()
    scanProgressChanged = Signal()

    def __init__(self, parent, stats):
        super().__init__(parent)
        self.examples = Examples()
        self.tab = "loss"
        self.section = "stage"
        self.metric = "share"
        self.grouped = False
        self.recent = False
        self.above = True
        self.key = "all"
        self.selected = set()
        self.motif = ""
        self.phase = ""
        self.errors = ERRORS
        self.repeat_only = False
        self.repetitions = Repetitions([], {})
        self._event = ""
        self.evidence = MotifIndex(self, parent.library)
        self.evidence.ready.connect(self._refresh)
        # Rebinding every statistics delegate for each game can starve the
        # event loop and delay the Cancel button during a scan.
        self.evidence.progressChanged.connect(self.scanProgressChanged)
        self.changed.connect(self.scanProgressChanged)
        self.update(stats)

    def update(self, stats):
        self.evidence.reset()
        self.stats = stats
        self.repetitions = Repetitions([], {})
        self.sections = {s["key"]: s["rows"] for s in stats.summary["groups"]}
        self._refresh()

    @property
    def numeric(self):
        return self.tab in ("loss", "period")

    def _count_row(self, key, title):
        return {"key": key, "title": title, "total": len(self.stats.links[key][1])}

    def _rows(self):
        summary = self.stats.summary
        if self.tab == "loss":
            return [summary["total"], *self.sections.get(self.section, [])]
        if self.tab == "period":
            return self.sections.get("period", [])
        if self.tab == "reached":
            return [summary["reached"], self._count_row("reached/win", "Победы"),
                    self._count_row("reached/draw", "Ничьи"),
                    self._count_row("reached/loss", "Поражения")]
        if self.tab == "categories":
            return summary["categories"]["rows"]
        if self.tab == "repeats":
            scan = self.evidence
            scan.ensure(self.stats.sources)
            if scan.busy or scan.cancelled or scan.error:
                self.repetitions = Repetitions([], {})
            else:
                self.repetitions = Repetitions(self.stats.own, scan.values, self.errors, self.phase, self.repeat_only)
            return self.repetitions.rows
        return [self._count_row("mates", "Все матовые линии"), *summary["mates"]]

    def _refresh(self):
        rows = self._rows()
        if self.tab == "categories":
            self.key = "categories"
            self._items = rows
            self._reload()
            return
        keys = [row["key"] for row in rows]
        if self.tab == "repeats":
            self.key = self._event
        if self.key not in keys:
            self.key = keys[0] if keys else ""
        if self.tab == "repeats" and self.key:
            self._event = self.key
        self._current = rows[keys.index(self.key)] if self.key else {}
        self._items = rows
        self._reload()

    def _reload(self):
        above = self.numeric and self.metric == "share" and self.above
        key = self.key + "/above" if above else self.key
        if self.tab == "categories":
            self._current, sources = self.stats.categories(self.selected)
            label = self._current["title"]
            if self.motif:
                self.evidence.ensure(self.stats.sources)
                sources = [s for s in sources if self.evidence.values.get((s.game_id, s.ply)) == self.motif]
                label += " · " + MOTIFS[self.motif]
        elif self.tab == "repeats":
            label = self._current.get("title", "")
            sources = self.repetitions.links.get(key, [])
        else:
            label, sources = self.stats.links.get(key, ("", []))
        if self.numeric and not self.recent:
            sources = sorted(sources, key=lambda source: source.drop, reverse=True)
        else:
            sources = sorted(sources, key=lambda source: source.sample.game.end_time, reverse=True)
        self.examples.load(label, sources, self.grouped and self.tab != "reached")
        self.changed.emit()
        self.rowsChanged.emit()

    @Property("QVariantMap", notify=changed)
    def view(self):
        field = self.metric if self.numeric else "total"
        if self.tab == "repeats":
            field = "games"
        maximum = max((row[field] or 0 for row in self._items), default=0)
        return {"tab": self.tab, "section": self.section, "metric": self.metric,
                "numeric": self.numeric, "key": self.key, "current": self._current,
                "rows": self._items, "selected": sorted(self.selected),
                "count": len(self.examples.shown), "motif": self.motif,
                "motifs": [{"key": k, "name": n} for k, n in MOTIFS.items()],
                "scanning": self.evidence.busy, "scanError": self.evidence.error,
                "scanDone": self.evidence.done, "scanTotal": self.evidence.total,
                "scanCancelled": self.evidence.cancelled, "phase": self.phase,
                "errors": sorted(self.errors), "errorOptions": ERROR_OPTIONS,
                "repeatOnly": self.repeat_only, "repeatTotal": self.repetitions.total,
                "repeatGames": self.repetitions.games,
                "scale": 100 if field == "share" else maximum or 1,
                "above": self.above and self.metric == "share", "recent": self.recent,
                "grouped": self.examples.grouped, "field": field}

    @Property(int, notify=scanProgressChanged)
    def scanProgress(self):
        return self.evidence.done

    @Property("QVariantMap", notify=rowsChanged)
    def detail(self):
        return self.examples.detail()

    @Slot(str)
    def switchTab(self, tab):
        if tab in TABS and self.tab != tab:
            if self.evidence.busy or self.evidence.cancelled:
                self.evidence.reset()
            self.tab = tab
            self._refresh()

    @Slot()
    def cancelScan(self):
        self.evidence.cancel()

    @Slot(str)
    def setPhase(self, phase):
        if self.tab == "repeats" and phase != self.phase and (not phase or phase in PHASES):
            self.phase = phase
            self._refresh()

    @Slot(str)
    def toggleError(self, key):
        if self.tab == "repeats" and key in ERRORS:
            self.errors = self.errors.symmetric_difference({key}) or ERRORS
            self._refresh()

    @Slot(bool)
    def setRepeatOnly(self, enabled):
        if self.tab == "repeats" and self.repeat_only != enabled:
            self.repeat_only = enabled
            self._refresh()

    @Slot()
    def resetRepeats(self):
        if self.tab == "repeats":
            self.errors, self.phase, self.repeat_only = ERRORS, "", False
            self._refresh()

    @Slot(str)
    def filterMotif(self, key):
        if self.tab != "categories" or key and key not in MOTIFS:
            return
        if not key and (self.evidence.busy or self.evidence.error):
            self.evidence.reset()
        self.motif = key
        self._reload()

    @Slot(str)
    def breakdown(self, section):
        if section in BREAKDOWNS and self.section != section:
            self.section = section
            self._refresh()

    @Slot(str)
    def measure(self, metric):
        if metric in ("share", "median") and metric != self.metric:
            self.metric = metric
            self.above = metric == "share"
            self._reload()

    @Slot(str)
    def select(self, key):
        if self.tab == "categories":
            if not key:
                self.selected.clear()
                self.motif = ""
                if self.evidence.busy or self.evidence.error:
                    self.evidence.reset()
            elif any(row["key"] == key for row in self._items):
                self.selected.symmetric_difference_update({key})
            self._refresh()
        elif self.tab == "repeats":
            row = next((row for row in self._items if row["key"] == key), None)
            if row and key != self.key:
                self._event = self.key = key
                self._current = row
                self._reload()
        elif key != self.key and any(row["key"] == key for row in self._items):
            self.key = key
            self._refresh()

    @Slot(bool)
    def subset(self, above):
        if self.above != above:
            self.above = above
            self._reload()

    @Slot(bool)
    def group(self, unique):
        self.grouped = unique
        self.examples.group(unique)
        self.changed.emit()
        self.rowsChanged.emit()

    @Slot(bool)
    def byDate(self, recent):
        self.recent = recent
        self._reload()

    @Slot()
    def more(self):
        self.examples.limit += PAGE
        self.rowsChanged.emit()
