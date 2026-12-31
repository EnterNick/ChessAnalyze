"""Validate a stored game link without selecting the game, profile, or study."""

from sqlite3 import DatabaseError

from PySide6.QtCore import Property, QObject, Signal, Slot

from .game import parse_pgn
from .motifs import read_evidence
from .review import Review


def read_source(library, game_id, report_id, history, profile):
    entry = library.get_game(game_id)
    if not entry:
        raise LookupError("Партия удалена. Выберите другой пример или обновите выборку.")
    try:
        review = Review(parse_pgn(entry.pgn))
    except (ValueError, KeyError) as exc:
        raise LookupError(str(exc)) from exc
    if history and review.history != history:
        raise LookupError("Запись партии изменилась. Обновите выборку.")
    values = {}
    if report_id:
        reports = library.reports(game_id, review.history)
        ready = any(r["id"] == report_id and r["status"] == "complete"
                    and r["count"] == r["total"] == review.length + 1
                    and (not profile or r["profile_key"] == profile) for r in reports)
        values = library.positions(report_id, review.frames) if ready else {}
        if len(values) != review.length + 1:
            raise LookupError("Отчёт недоступен. Выберите другой профиль или обновите выборку.")
    return entry, review, values


class RepetitionPreview(QObject):
    """The statistics board never owns navigation, annotations or engine state."""

    changed = Signal()

    def __init__(self, lab):
        super().__init__(lab)
        self.lab = lab
        self.review = None
        self.error = ""
        self.flipped = False
        lab.insights.changed.connect(self.clear)

    @Property("QVariantMap", notify=changed)
    def state(self):
        return {"error": self.error, "flipped": self.flipped,
                "position": self.review.snapshot() if self.review else {}}

    @Slot()
    def clear(self):
        if self.review or self.error:
            self.review = None
            self.error = ""
            self.changed.emit()

    @Slot(int)
    def load(self, index):
        examples = self.lab.insights.examples
        if not 0 <= index < len(examples.shown) or self.lab.insights.view["tab"] != "repeats":
            self.clear()
            return
        source = examples.shown[index]
        record = source.sample.record
        self.review = None
        self.error = ""
        try:
            if source.game_id in examples.unavailable:
                raise LookupError(examples.unavailable[source.game_id])
            library = self.lab.library
            _, review, values = read_source(library, source.game_id, record.report_id,
                                            record.line.history, self.lab.filters["profile"])
            read_evidence(library.db, source)
            review.set_report(values, rules=record.rules, checks=record.checks)
            review.select(source.ply)
            self.flipped = source.sample.side == "b"
            self.review = review
        except (DatabaseError, LookupError, ValueError):
            self.error = "Партия или отчёт изменились. Обновите статистику."
        self.changed.emit()

    @Slot(str, int)
    def show(self, line, step):
        if not self.review:
            return
        if line == "game":
            self.review.compare(-1)
        elif line in ("reply", "best"):
            self.review.compare(step, line == "reply")
        self.changed.emit()
