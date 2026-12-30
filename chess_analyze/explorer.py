"""An opening book of observed moves. Visits count distinct games, not plies."""

from collections import defaultdict
from statistics import median

import chess
from PySide6.QtCore import Property, QObject, Signal, Slot

from .analytics import Source, fraction, measure, results
from .openings import dictionary, position_key
from .review import Frame, square_pair


def grouped_scores(sources):
    numeric = [s.score.cp for s in sources if s.score and s.score.cp is not None]
    mates = [s.score for s in sources if s.score and s.score.label.startswith("#")]
    return {"cp": median(numeric) / 100 if numeric else None, "cpCount": len(numeric),
            "mates": len(mates), "evaluated": sum(bool(s.score) for s in sources)}


def opening_through(source):
    """Use only the positions reached by this move, never a later variation."""
    line = source.sample.record.line
    names = dictionary()
    if source.ply == len(line.points) and line.last in names:
        return names[line.last]
    for index in range(min(source.ply, len(line.points) - 1), -1, -1):
        key = line.points[index].key
        if key in names:
            return names[key]
    return ""


class Book:
    def __init__(self, samples, threshold):
        self.by_position = defaultdict(list)
        self.threshold = threshold
        self.problems = []
        self.nonstandard = 0
        self.links = {}
        frequent = defaultdict(list)
        initial = position_key(chess.Board())
        for sample in samples:
            if sample.record.line.points[0].key != initial:
                self.nonstandard += 1
            seen = set()
            for index, point in enumerate(sample.record.line.points):
                if point.key in seen:
                    continue
                seen.add(point.key)
                self.by_position[point.key].append(Source(sample, index))
                if point.turn == sample.side and sample.record.report_id:
                    move = Source(sample, index + 1)
                    if move.drop is not None and move.drop > threshold:
                        frequent[(point.key, point.uci)].append(move)
            if sample.record.line.last not in seen:
                self.by_position[sample.record.line.last].append(Source(sample, len(sample.record.line.points)))
        for (key, uci), sources in frequent.items():
            if len(sources) >= 2:
                self.problems.append((key, uci, sources))
        self.problems.sort(key=lambda group: (-len(group[2]), -median(s.drop for s in group[2])))

    def describe(self, board, role=""):
        self.links = {}
        key = position_key(board)
        turn = "w" if board.turn else "b"
        visits = [s for s in self.by_position.get(key, [])
                  if not role or (s.sample.side == turn) == (role == "own")]
        groups = defaultdict(list)
        for source in visits:
            points = source.sample.record.line.points
            if source.ply < len(points):
                point = points[source.ply]
                groups[point.uci].append(Source(source.sample, source.ply + 1))
        count = sum(map(len, groups.values()))
        self.links["position"] = ("Партии в позиции", visits)
        rows = []
        for uci, sources in sorted(groups.items(), key=lambda item: (-len(item[1]), item[0])):
            name = sources[0].point.san
            self.links[uci] = ("После " + name, sources)
            mine = [s for s in sources if s.sample.side == turn]
            evaluated = measure(mine, self.threshold)
            rows.append({"uci": uci, "san": name, "count": len(sources),
                         "frequency": fraction(len(sources), count), "own": len(mine),
                         "loss": evaluated["median"], "lossCount": evaluated["n"], "over": evaluated["above"],
                         **results(sources), **grouped_scores(sources)})
        issues = []
        for i, (_, _, sources) in enumerate(self.problems):
            name = sources[0].point.title
            self.links[f"issue-{i}"] = (name, sources)
            issues.append({"key": f"issue-{i}", "index": i, "title": name,
                           "name": opening_through(sources[0]),
                           "count": len(sources), "median": median(s.drop for s in sources)})
        return {"nonstandard": self.nonstandard, "visits": len(visits), "count": count, "ended": len(visits) - count, "rows": rows,
                "problems": issues, "own": sum(s.sample.side == turn for s in visits),
                "role": role, **results(visits)}


class Explorer(QObject):
    changed = Signal()
    displayChanged = Signal()
    detailRequested = Signal(str, object)
    studyRequested = Signal(int, int, int)

    def __init__(self, parent):
        super().__init__(parent)
        self.book = Book([], 5)
        self.board = chess.Board()
        self.role = ""
        self._flipped = False
        self._refresh()

    def update(self, book):
        self.book = book
        self._refresh()

    def _refresh(self):
        board = self.board.root()
        history = []
        names = dictionary()
        opening = names.get(position_key(board), "")
        for ply, move in enumerate(self.board.move_stack, 1):
            history.append({"ply": ply, "title": str(board.fullmove_number) +
                            (". " if board.turn else "... ") + board.san(move)})
            board.push(move)
            opening = names.get(position_key(board), opening)
        name = "Начальная позиция" if not history and board.fen() == chess.STARTING_FEN else "Позиция из партии"
        self._state = {**self.book.describe(self.board, self.role),
                       "name": opening or name, "history": history, "custom": self.board.root().fen() != chess.STARTING_FEN}
        frame = Frame.initial(self.board)
        self._position = {"pieces": [{"at": sq, "type": symbol} for sq, symbol in frame.pieces],
                          "fen": frame.fen, "turn": frame.turn, "check": frame.check, "arrows": [],
                          "preview": False, "ply": len(history), "shown": history[-1]["title"] if history else name,
                          "last": square_pair(self.board.peek() if history else None)}
        self.changed.emit()

    @Property("QVariantMap", notify=changed)
    def state(self):
        return self._state

    @Property("QVariantMap", notify=changed)
    def position(self):
        return self._position

    @Property(bool, notify=displayChanged)
    def flipped(self):
        return self._flipped

    @Property(bool, constant=True)
    def motion(self):
        return False

    @Slot()
    def flip(self):
        self._flipped = not self._flipped
        self.displayChanged.emit()

    @Slot(str)
    def setRole(self, role):
        self.role = role if role in ("own", "opponent") else ""
        self._refresh()

    def set_position(self, board, flipped=False):
        self.board = board.copy()
        self.role = ""
        self._flipped = flipped
        self._refresh()
        self.displayChanged.emit()

    @Slot()
    def reset(self):
        self.board = chess.Board()
        self.role = ""
        self._refresh()

    @Slot(int)
    def backTo(self, ply):
        while self.board.move_stack and len(self.board.move_stack) > max(0, ply):
            self.board.pop()
        self.role = ""
        self._refresh()

    @Slot(str)
    def follow(self, uci):
        if any(row["uci"] == uci for row in self._state["rows"]):
            self.board.push_uci(uci)
            self.role = ""
            self._refresh()

    @Slot(int, result="QVariantList")
    def legal(self, start):
        moves = [chess.Move.from_uci(row["uci"]) for row in self._state["rows"]]
        return sorted({m.to_square for m in moves if m.from_square == start})

    @Slot(int, int, str, result=str)
    def move(self, start, end, promotion):
        prefix = chess.square_name(start) + chess.square_name(end)
        choices = [row["uci"] for row in self._state["rows"] if row["uci"].startswith(prefix)]
        if len(choices) > 1 and not promotion:
            return "promotion"
        if choices and not promotion:
            self.follow(choices[0])
            return "ok"
        if prefix + promotion in choices:
            self.follow(prefix + promotion)
            return "ok"
        return ""

    @Slot(str)
    def details(self, key):
        if key in self.book.links:
            label, sources = self.book.links[key]
            self.detailRequested.emit(label, sources)

    @Slot()
    def study(self):
        sources = self.book.links["position"][1]
        if sources:
            current = [move.uci() for move in self.board.move_stack]

            def same_history(source):
                points = source.sample.record.line.points
                return (source.ply == len(current) and source.sample.record.line.initial_fen == self.board.root().fen()
                        and all(point.uci == uci for point, uci in zip(points, current)))

            ref = next((source for source in sources if same_history(source)), sources[0])
            self.studyRequested.emit(ref.game_id, ref.ply, ref.sample.record.report_id)

    @Slot(int)
    def issue(self, index):
        if 0 <= index < len(self.book.problems):
            source = self.book.problems[index][2][0]
            points = source.sample.record.line.points
            board = chess.Board(source.sample.record.line.initial_fen)
            for point in points[:source.ply - 1]:
                board.push_uci(point.uci)
            self.set_position(board, source.sample.side == "b")
