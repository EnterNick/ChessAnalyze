"""A user's move tree. Main-line node numbers coincide with PGN ply numbers."""

from dataclasses import dataclass, field
from hashlib import sha256

import chess

from .game import MAX_PLIES
from .review import Frame, Review, square_pair


@dataclass
class Node:
    parent: int
    frame: Frame
    children: list[int] = field(default_factory=list)
    arrows: list[tuple[int, int]] = field(default_factory=list)
    marked: bool = False


def route_key(board):
    """Include the full path, even when two positions have identical FENs."""
    moves = " ".join(move.uci() for move in board.move_stack)
    return sha256(f"{board.root().fen()} {moves}".encode()).hexdigest()


@dataclass(frozen=True)
class Preview:
    """An engine line rooted in a known node. Its frames never enter the exported tree."""
    frames: tuple[Frame, ...]
    offset: int

    def at(self, offset):
        return Preview(self.frames, max(0, min(offset, len(self.frames) - 1)))


class Study:
    def __init__(self, review: Review, saved=None):
        self.review = review
        self.nodes = {i: Node(i - 1, frame, [i + 1] if i < review.length else [])
                      for i, frame in enumerate(review.frames)}
        self.next_id = review.length + 1
        self.cursor = None
        self.preview: Preview | None = None
        self.preferred = {}
        if saved:
            for index, parent, uci in saved["moves"]:
                board = chess.Board(self.nodes[parent].frame.fen)
                move = board.parse_uci(uci)
                self._add(parent, board, move, index)
            for index, arrows, marked in saved["notes"]:
                node = self.nodes[index]
                node.arrows = [tuple(pair) for pair in arrows]
                node.marked = marked

    def dump(self):
        moves, notes = [], []
        for index, node in self.nodes.items():
            if index > self.review.length:
                moves.append([index, node.parent, node.frame.move.uci()])
            if node.marked or node.arrows:
                notes.append([index, node.arrows.copy(), node.marked])
        return {"moves": moves, "notes": notes}

    @property
    def active(self):
        return self.cursor is not None

    @property
    def index(self):
        if self.active:
            return self.cursor
        return self.review.root if self.review.branch == 0 else self.review.ply

    def path(self, index):
        route = []
        while index >= 0:
            route.append(index)
            index = self.nodes[index].parent
        return route[::-1]

    @property
    def transient(self):
        if self.preview:
            return self.preview
        if not self.active and self.review.branch > 0:
            return Preview(tuple(self.review.variation), self.review.branch)
        return None

    @property
    def preview_root(self):
        return self.index if self.active else self.review.root

    @property
    def shown_node(self):
        """A preview may follow a path that's already saved (including the game)."""
        preview = self.transient
        if not preview:
            return self.index
        index = self.preview_root
        for frame in preview.frames[1:preview.offset + 1]:
            index = next((child for child in self.nodes[index].children
                          if self.nodes[child].frame.move == frame.move), None)
            if index is None:
                break
        return index

    def board(self, index=None):
        preview = self.transient if index is None else None
        if index is None:
            index = self.preview_root if preview else self.index
        board = self.review.game.board()
        for key in self.path(index)[1:]:
            board.push(self.nodes[key].frame.move)
        if preview:
            for frame in preview.frames[1:preview.offset + 1]:
                board.push(frame.move)
        return board

    def examine(self, tokens, previous):
        """Preview a new search line without modifying the tree, even from a preview."""
        if not self.active or not tokens:
            return
        root = self.index
        prefix = 0
        if self.preview and self.preview.offset:
            prefix = self.preview.offset - int(previous)
        elif previous:
            root = self.nodes[root].parent
            if root < 0:
                return
        frames = list(self.preview.frames[:prefix + 1]) if prefix else [self.nodes[root].frame]
        board = self.board(root)
        for frame in frames[1:]:
            board.push(frame.move)
        if len(board.move_stack) + len(tokens) > MAX_PLIES:
            raise ValueError("Слишком длинная линия.")
        for token in tokens:
            move = board.parse_uci(token)
            if not move or board.is_game_over():
                raise ValueError("Продолжение невозможно.")
            frames.append(frames[-1].advance(board, move))
        self.visit(root)
        self.preview = Preview(tuple(frames), prefix + 1)

    def commit_preview(self, whole=False):
        preview = self.transient
        if not preview:
            return
        root = self.preview_root
        frames = preview.frames[1:] if whole else preview.frames[1:preview.offset + 1]
        board = self.board(root)
        if len(board.move_stack) + len(frames) > MAX_PLIES:
            raise ValueError("Слишком длинная линия.")
        # Validate against the full history before committing the first move.
        for frame in frames:
            if not board.is_legal(frame.move) or board.is_game_over():
                raise ValueError("Продолжение невозможно.")
            board.push(frame.move)
        self.visit(root)
        for frame in frames:
            self.play(frame.move)

    def leave(self):
        self.cursor = self.preview = None
        self.review.compare(-1)

    def _add(self, parent, board, move, index):
        frame = self.nodes[parent].frame.advance(board, move)
        self.nodes[index] = Node(parent, frame)
        self.nodes[parent].children.append(index)
        self.next_id = max(self.next_id, index + 1)

    def visit(self, index):
        if index not in self.nodes:
            return
        self.preview = None
        self.cursor = index
        while index > 0:
            parent = self.nodes[index].parent
            self.preferred[parent] = index
            index = parent

    def start(self, before=False):
        if before:
            self.visit(max(0, self.review.ply - 1))
        elif self.transient:
            self.commit_preview()
        else:
            self.visit(self.index)

    def play(self, move):
        board = self.board()
        if not move or not board.is_legal(move) or board.is_game_over():
            raise ValueError("Этот ход невозможен в текущей позиции.")
        if len(board.move_stack) >= MAX_PLIES:
            raise ValueError("Достигнут предел длины варианта.")
        if self.transient:
            self.commit_preview()
        elif not self.active:
            self.start()
        parent = self.cursor
        for child in self.nodes[parent].children:
            if self.nodes[child].frame.move == move:
                self.visit(child)
                return
        index = self.next_id
        self._add(parent, board, move, index)
        self.visit(index)

    def step(self, delta):
        if self.preview:
            self.preview = self.preview.at(self.preview.offset + delta)
        elif delta < 0:
            self.visit(self.nodes[self.index].parent)
        else:
            choices = self.nodes[self.index].children
            if choices:
                self.visit(self.preferred.get(self.index, choices[0]))

    def last(self):
        if self.preview:
            self.preview = self.preview.at(len(self.preview.frames) - 1)
            return
        while self.nodes[self.index].children:
            self.cursor = self.preferred.get(self.index, self.nodes[self.index].children[0])

    def remove(self):
        """Remove the current move and descendants. Recorded moves are immutable."""
        if self.index <= self.review.length:
            return
        parent = self.nodes[self.index].parent
        pending = [self.index]
        self.nodes[parent].children.remove(self.index)
        self.preferred.pop(parent, None)
        while pending:
            key = pending.pop()
            pending.extend(self.nodes.pop(key).children)
            self.preferred.pop(key, None)
        self.visit(parent)

    def arrow(self, start, end):
        if start not in chess.SQUARES or end not in chess.SQUARES:
            return
        if self.shown_node is None:
            self.commit_preview()
        arrows = self.nodes[self.shown_node].arrows
        pair = start, end
        if pair in arrows:
            arrows.remove(pair)
        else:
            arrows.append(pair)

    def bookmark(self):
        if self.shown_node is None:
            self.commit_preview()
        node = self.nodes[self.shown_node]
        node.marked = not node.marked

    def line(self, index):
        start = index
        while start > self.review.length:
            start = self.nodes[start].parent
        return [i for i in self.path(index) if i == start or i > self.review.length]

    def menu(self):
        rows = []
        for key, node in self.nodes.items():
            custom = key > self.review.length
            tip = custom and not node.children
            if not tip and not node.marked and not node.arrows:
                continue
            path = self.line(key)
            text = " ".join(self.nodes[i].frame.title for i in path[1:]) if custom else node.frame.title
            if len(path) > 5:
                text = self.nodes[path[1]].frame.title + " … " + self.nodes[key].frame.title
            prefix = "★ " if node.marked else "↗ " if node.arrows else ""
            rows.append({"id": key, "title": prefix + text, "marked": node.marked, "custom": custom})
        return rows

    def describe(self, key):
        node = self.nodes[key]
        return {"id": key, "title": node.frame.title, "custom": key > self.review.length,
                "marked": node.marked, "current": self.index == key}

    def descendants(self):
        pending = self.nodes[self.index].children.copy()
        count = 0
        while pending:
            count += 1
            pending.extend(self.nodes[pending.pop()].children)
        return count

    def continuation(self, first):
        path = [first]
        while self.nodes[path[-1]].children:
            index = path[-1]
            path.append(self.preferred.get(index, self.nodes[index].children[0]))
        return [self.describe(i) for i in path]

    def state(self):
        node = self.nodes[self.index]
        route = self.line(self.index)
        parent = node.parent
        shown = self.nodes.get(self.shown_node)
        next_id = self.preferred.get(self.index, node.children[0] if node.children else None)
        nxt = self.nodes[next_id].frame.title if next_id is not None else ""
        if self.transient:
            step = self.transient.offset + 1
            nxt = self.transient.frames[step].title if step < len(self.transient.frames) else ""
        elif self.review.branch == 0 and not self.active:
            nxt = self.review.variation[1].title
        elif not self.active:
            nxt = self.review.frames[self.index + 1].title if self.index < self.review.length else ""
        return {
            "next": nxt, "descendants": self.descendants() if self.index > self.review.length else 0,
            "forks": [key for key, n in self.nodes.items() if key <= self.review.length and
                      any(i > self.review.length for i in n.children)],
            "active": self.active, "index": self.index, "root": route[0],
            "marked": bool(shown and shown.marked), "custom": self.index > self.review.length,
            "known": self.shown_node, "arrows": len(shown.arrows) if shown else 0,
            "line": [self.describe(i) for i in route],
            "children": [self.describe(i) for i in node.children],
            "siblings": [self.describe(i) for i in self.nodes[parent].children] if parent >= 0 else [],
            "menu": self.menu(), "count": len(self.nodes) - self.review.length - 1
        }

    def snapshot(self):
        snapshot = self.review.snapshot()
        node = self.nodes[self.index]
        if self.active:
            frame = self.preview.frames[self.preview.offset] if self.preview else node.frame
            ev = None if self.preview and self.preview.offset else self.review.evals.get(self.index)
            snapshot.update(
                shown=frame.title, preview=True, branch=-1, responding=False, grade={}, atStart=self.index == 0,
                atEnd=not node.children, check=frame.check, turn=frame.turn, fen=frame.fen,
                clocks=frame.clocks, last=square_pair(frame.move), arrows=[],
                pieces=[{"at": sq, "type": symbol} for sq, symbol in frame.pieces],
                eval=ev.label if ev else "", wdl=list(ev.wdl) if ev else [],
            )
        if self.preview:
            snapshot.update(atStart=self.preview.offset == 0,
                            atEnd=self.preview.offset == len(self.preview.frames) - 1)
        key = self.shown_node
        if key is not None:
            snapshot["arrows"].extend({"path": list(path), "kind": "user"} for path in self.nodes[key].arrows)
            if self.transient and (ev := self.review.evals.get(key)):
                snapshot.update(eval=ev.label, wdl=list(ev.wdl))
        snapshot.update(study=self.active, temporary=bool(self.transient),
                        step=self.transient.offset if self.transient else -1)
        return snapshot

    def annotate(self, output, only_current=False):
        """Attach selected variations to a fresh PGN, preserving the recorded ending."""
        targets = dict(enumerate([output, *output.mainline()]))
        allowed = set(self.path(self.index)) if only_current else None
        end = self.review.length
        continuation = None
        for key, node in self.nodes.items():
            if key > end:
                if allowed is not None and key not in allowed:
                    continue
                parent = targets[node.parent]
                if node.parent == end:
                    # An analysis after a resignation must not extend the main line.
                    if continuation is None:
                        continuation = parent.parent.add_variation(parent.move, comment="После окончания партии")
                    parent = continuation
                move = node.frame.move
                targets[key] = parent.variation(move) if parent.has_variation(move) else parent.add_variation(move)
            target = targets[key]
            if node.arrows:
                target.set_arrows(node.arrows)
            if node.marked:
                target.comments.append("Закладка")
