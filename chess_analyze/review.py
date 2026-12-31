"""Read-only game replay and a separate cursor for an engine variation."""

from dataclasses import dataclass

import chess
import chess.pgn

from .checks import assess, checkable
from .engine import Evaluation, loss
from .explanations import explain, explanation_version, legal_line
from .game import clock_label, fingerprint
from .grading import LABELS, RULES, badge
from .openings import dictionary


def square_pair(move: chess.Move | None):
    return [move.from_square, move.to_square] if move else []


def after_move(board, pieces, move):
    """Keep piece identities stable across moves for the board animation."""
    tokens = list(pieces)
    squares = {square: i for i, (square, _) in enumerate(tokens) if square >= 0}
    source, dest = move.from_square, move.to_square
    if board.is_capture(move):
        captured = dest
        if board.is_en_passant(move):
            captured += -8 if board.turn else 8
        tokens[squares[captured]] = (-1, "")
    if board.is_castling(move):
        rank = chess.square_rank(source)
        kingside = board.is_kingside_castling(move)
        rook = squares[chess.square(7 if kingside else 0, rank)]
        tokens[rook] = (chess.square(5 if kingside else 3, rank), tokens[rook][1])
    board.push(move)
    tokens[squares[source]] = (dest, board.piece_at(dest).symbol())
    return tokens


@dataclass
class Frame:
    fen: str
    pieces: list
    turn: str
    check: int
    clocks: dict
    number: int = 0
    side: str = ""
    san: str = ""
    move: chess.Move | None = None

    @property
    def title(self):
        if not self.move:
            return "Начало"
        return f"{self.number}{'.' if self.side == 'w' else '...'} {self.san}"

    @classmethod
    def initial(cls, board):
        pieces = [(sq, p.symbol()) for sq, p in sorted(board.piece_map().items())]
        return cls(board.fen(), pieces, "w" if board.turn else "b",
                   board.king(board.turn) if board.is_check() else -1, {"w": "", "b": ""})

    def advance(self, board, move, clock=None):
        san, number = board.san(move), board.fullmove_number
        clocks = {**self.clocks, self.turn: clock_label(clock)}
        pieces = after_move(board, self.pieces, move)
        check = board.king(board.turn) if board.is_check() else -1
        return Frame(board.fen(), pieces, "w" if board.turn else "b", check,
                     clocks, number, self.turn, san, move)


def _readings(board, move, assessment):
    """Keep both alternatives visible even when the searches disagree."""
    if len(assessment.readings) < 2:
        return []
    played = board.copy()
    played.push(move)
    rows = []
    for reading in assessment.readings:
        first = legal_line(board, reading.before)
        reply = legal_line(played, reading.after)
        rows.append({"title": LABELS[reading.result.key][0], "nodes": reading.nodes,
                     "reversed": reading.result.reason == "reversed",
                     "score": f"{reading.before.label} → {reading.after.label}",
                     "best": board.variation_san(first[:6]) if first else "—",
                     "played": board.variation_san([move, *reply[:5]]),
                     "drop": reading.result.drop, "smooth": reading.result.smooth})
    return rows


class Review:
    def __init__(self, game: chess.pgn.Game, *, rules=RULES):
        self.game = game
        self.history = fingerprint(game)
        board = game.board()
        self.frames = [Frame.initial(board)]
        for node in game.mainline():
            self.frames.append(self.frames[-1].advance(board, node.move, node.clock()))
        self.evals: dict[int, Evaluation] = {}
        self.rules = rules
        self.checks = {}
        self.can_check = False
        self.ply = 0
        self.branch = -1
        self.best: list[Frame] = []
        self.reply: list[Frame] = []
        self.responding = False
        self.details = {}
        self.marks = []
        self.damaged = set()
        self.has_report = False
        self._grades = {}

    @property
    def length(self):
        return len(self.frames) - 1

    @property
    def variation(self):
        return self.reply if self.responding else self.best

    @property
    def root(self):
        return self.ply if self.responding else self.ply - 1

    def select(self, ply: int):
        self.ply = min(max(ply, 0), self.length)
        self.branch = -1
        self.responding = False
        self.refresh_line()

    def set_report(self, values, damaged=(), *, active=True, rules=None, checks=None):
        # Caches belong to this review and the current report only.
        self.evals = values
        self.rules = rules or self.rules
        self.checks = (checks or {}) if self.rules == RULES else {}
        self.has_report = active
        self.damaged = set(damaged)
        self._grades.clear()
        self.refresh_line()

    def _assessment(self, ply, board):
        before, after = self.evals.get(ply - 1), self.evals.get(ply)
        saved = self._grades.get(ply)
        if saved and saved[0] is before and saved[1] is after:
            return saved[2]
        result = assess(board, self.frames[ply].move, before, after, rules=self.rules,
                        checks=self.checks.get(ply, ()), damaged=ply in self.damaged or ply - 1 in self.damaged)
        self._grades[ply] = before, after, result
        return result

    def _line(self, pos, root, moves):
        if not moves:
            return []
        frames = [self.frames[root]]
        board = pos.copy(stack=False)
        for move in moves:
            frames.append(frames[-1].advance(board, move))
        return frames

    def refresh_line(self):
        self.best, self.reply = [], []
        self.details, self.marks = {}, []
        self.can_check = False
        if not self.ply:
            self.compare(-1)
            return
        played = self.frames[self.ply]
        pos = self.game.board()
        for i in range(1, self.ply):
            pos.push(self.frames[i].move)
        assessment = self._assessment(self.ply, pos)
        before, after = assessment.effective.before, assessment.effective.after
        best = legal_line(pos, before)
        self.best = self._line(pos, self.ply - 1, best)
        pos.push(played.move)
        reply = legal_line(pos, after)
        self.reply = self._line(pos, self.ply, reply)
        pos.pop()
        self.compare(self.branch, self.responding)
        if self.has_report or self.evals or self.damaged:
            result = assessment.result
            self.can_check = checkable(result) and len(self.checks.get(self.ply, ())) < 2
            info = explain(pos, played.move, before, after, result, lines=(best, reply))
            attack = info.attack
            self.details = {**result.badge(), "text": info.text, "reason": info.reason,
                            "drop": result.drop, "smooth": result.smooth, "signed": result.signed,
                            "rules": result.rules, "readings": _readings(pos, played.move, assessment),
                            "canCheck": self.can_check,
                            "motif": info.motif, "alternative": info.alternative, "reply": info.reply,
                            "explanationVersion": explanation_version(self.rules),
                            "factLine": attack.line if attack else ("reply" if info.tactic else ""),
                            "factStep": attack.step if attack else int(bool(info.tactic)),
                            "factFrom": attack.attacker if attack else -1,
                            "factTo": attack.target if attack else -1,
                            "factVacated": attack.vacated if attack else -1,
                            "opening": dictionary().get(played.fen.rsplit(" ", 2)[0], "")}
            if info.tactic:
                self.marks = [{"path": pair, "kind": "threat"} for pair in info.tactic.marks()]
            elif attack:
                self.marks = [{"path": [attack.attacker, attack.target],
                               "kind": "threat" if attack.line == "reply" else "engine"}]

    def compare(self, index: int, reply=False):
        self.responding = bool(reply and index >= 0 and self.reply)
        frames = self.reply if reply else self.best
        self.branch = max(-1, min(index, len(frames) - 1))

    def step(self, delta: int):
        if self.branch >= 0:
            self.compare(max(0, self.branch + delta), self.responding)
        else:
            self.select(self.ply + delta)

    def drop_at(self, index):
        if not index:
            return None
        frame = self.frames[index]
        return loss(self.evals.get(index - 1), self.evals.get(index), frame.move.uci(), frame.side)

    def largest(self, side=""):
        eligible = ((value, -i) for i in range(1, len(self.frames))
                    if (not side or self.frames[i].side == side)
                    and (value := self.drop_at(i)) is not None and value > 0)
        return -max(eligible, default=(0, 0))[1]

    def timeline(self):
        rows, graph, losses = [], [], []
        counts = {key: {"w": [], "b": []} for key in LABELS}
        board = self.game.board()
        for i, frame in enumerate(self.frames):
            ev = self.evals.get(i)
            graph.append({"value": ev.plot if ev else None, "score": ev.label if ev else "",
                          "title": frame.title, "wdl": list(ev.wdl) if ev else [],
                          "numeric": bool(ev and ev.cp is not None)})
            if i == 0:
                continue
            if not rows or rows[-1]["number"] != frame.number:
                rows.append({"number": frame.number, "w": None, "b": None})
            previous = self.evals.get(i - 1)
            change = ""
            if ev and previous and not ev.terminal:
                if ev.mate is not None and previous.mate is None:
                    change = ev.label
                elif ev.mate is None and previous.mate is not None:
                    change = "#×"
            value = self.drop_at(i)
            if value is not None and value > 0:
                losses.append({"ply": i, "side": frame.side, "title": frame.title, "value": value})
            decision = self._assessment(i, board).result
            counts[decision.category][frame.side].append(i)
            rows[-1][frame.side] = {"index": i, "san": frame.san, "loss": value,
                                    "mate": change, "grade": decision.badge()}
            board.push(frame.move)
        losses.sort(key=lambda item: -item["value"])
        totals = [{**badge(key), **sides} for key, sides in counts.items() if sides["w"] or sides["b"]]
        return {"rows": rows, "graph": graph, "losses": losses, "totals": totals,
                "whiteMax": next((x["ply"] for x in losses if x["side"] == "w"), 0),
                "blackMax": next((x["ply"] for x in losses if x["side"] == "b"), 0),
                "maximum": losses[0]["ply"] if losses else 0, "length": self.length}

    def snapshot(self):
        played = self.frames[self.ply]
        preview = self.branch >= 0
        shown = self.variation[self.branch] if preview else played
        before = self.evals.get(self.ply - 1)
        after = self.evals.get(self.ply)
        root = self.branch == 0
        ev = before if root and not self.responding else (after if self.branch <= 0 else None)
        if root and self.details.get("status") in ("confirmed", "neutral"):
            effective = self._grades[self.ply][2].effective
            ev = effective.after if self.responding else effective.before
        line = self.best[1:]
        engine_move = line[0].move if line else None
        arrows = []
        if root and self.responding:
            arrows.append({"path": square_pair(self.reply[1].move), "kind": "threat"})
        elif root:
            if played.move != engine_move:
                arrows.append({"path": square_pair(played.move), "kind": "played"})
            arrows.append({"path": square_pair(engine_move), "kind": "engine"})
        elif (self.marks and self.branch == self.details["factStep"]
              and self.responding == (self.details["factLine"] == "reply")):
            arrows.extend(self.marks)
        return {
            "ply": self.ply, "branch": self.branch, "preview": preview, "responding": self.responding,
            "grade": self.details, "response": [f.title for f in self.reply[1:]],
            "actualNext": self.frames[self.ply + 1].title if self.ply < self.length else "",
            "atStart": self.branch == 0 if preview else self.ply == 0,
            "atEnd": self.branch == len(self.variation) - 1 if preview else self.ply == self.length,
            "pieces": [{"at": sq, "type": symbol} for sq, symbol in shown.pieces],
            "check": shown.check, "turn": shown.turn, "clocks": shown.clocks, "fen": shown.fen,
            "last": [] if root and not self.responding else square_pair(shown.move), "arrows": arrows,
            "played": played.title, "side": played.side, "shown": shown.title,
            "loss": self.drop_at(self.ply), "recommended": line[0].title if line else "",
            "before": before.label if before else "", "after": after.label if after else "",
            "eval": ev.label if ev else "", "wdl": list(ev.wdl) if ev else [],
            "depth": before.depth if before else 0, "nodes": before.nodes if before else 0,
            "line": [f.title if j == 0 or f.side == "w" else f.san for j, f in enumerate(line)],
        }
