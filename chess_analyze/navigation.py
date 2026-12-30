"""One return point in the recorded game, independent of temporary and saved paths."""

from dataclasses import dataclass

from .study import Preview, Study


@dataclass(frozen=True)
class Location:
    ply: int
    node: int | None
    preview: Preview | None
    branch: int
    title: str
    responding: bool

    @classmethod
    def capture(cls, study):
        return cls(study.review.ply, study.cursor, study.transient, study.review.branch,
                   study.snapshot()["shown"], study.review.responding)

    def restore(self, study):
        if self.node is not None and self.node not in study.nodes:
            return
        study.leave()
        study.review.select(self.ply)
        if self.node is not None:
            study.visit(self.node)
            study.preview = self.preview
        elif self.preview and self.preview.frames != tuple(
                study.review.reply if self.responding else study.review.best):
            # A different report can have a different principal variation.
            study.visit(self.ply if self.responding else self.ply - 1)
            study.preview = self.preview
        else:
            study.review.compare(self.branch, self.responding)


@dataclass
class Edit:
    tree: dict
    location: Location
    preferred: dict
    last: Location | None
    label: str


class Navigation:
    def __init__(self, study: Study):
        self.study = study
        self.last = None
        self.unsaved = False
        self.undo = None

    def checkpoint(self, label):
        return Edit(self.study.dump(), Location.capture(self.study), self.study.preferred.copy(),
                    self.last, label)

    def revert(self):
        edit = self.undo
        self.study = Study(self.study.review, edit.tree)
        self.study.preferred = edit.preferred
        edit.location.restore(self.study)
        self.last = edit.last
        self.undo = None
        return self.study

    def prune(self):
        if self.last and self.last.node is not None and self.last.node not in self.study.nodes:
            self.last = None

    def remember(self):
        tree = self.study
        if tree.active or tree.review.branch > 0:
            self.last = Location.capture(tree)

    def to_game(self, ply=None):
        self.remember()
        self.study.leave()
        if ply is not None:
            self.study.review.select(ply)

    def resume(self):
        if self.last:
            self.last.restore(self.study)

    def open_saved(self, key):
        tree = self.study
        if key not in tree.nodes:
            return
        if key <= tree.review.length:
            self.to_game(key)
            return
        root = tree.line(key)[0]
        if not tree.active or root != tree.line(tree.index)[0]:
            self.to_game(min(root + 1, tree.review.length))
        tree.visit(key)

    def compare(self, offset, reply=False):
        self.remember()
        self.study.leave()
        self.study.review.compare(offset, reply)

    def start(self, before):
        tree = self.study
        if before:
            tree.leave()
            tree.start(True)
        elif not tree.active:
            if tree.transient:
                view, origin = tree.transient, tree.preview_root
                tree.visit(origin)
                tree.preview = view
            else:
                tree.start()
        tree.review.compare(-1)

    def state(self):
        tree = self.study
        review = tree.review
        state = tree.state()
        active = tree.active
        root = state["root"] if active else max(0, review.ply - 1)
        live = tree.preview
        saved = self._lines(root)
        preview = tree.transient
        state.update(
            unsaved=self.unsaved, undo=self.undo.label if self.undo else "",
            resume=self.last.title if self.last else "",
            base=root, baseTitle=tree.nodes[root].frame.title,
            playedLine=[tree.describe(i) for i in range(root + 1, min(root + 4, review.length + 1))],
            variations=saved,
            showReportLine=bool(review.best) and root == review.ply - 1 and not live,
            liveLine=[f.title for f in live.frames[1:]] if live else [],
            liveRoot=live.frames[0].title if live and tree.index != root else "",
            previewSize=len(preview.frames) - 1 if preview else 0,
            temporary=bool(preview), source=self._source(),
            before=tree.nodes[tree.index].frame.title,
        )
        return state

    def _lines(self, root):
        tree = self.study
        choices = [i for i in tree.nodes[root].children if i > tree.review.length]
        if tree.active and tree.index > tree.review.length:
            chosen = tree.line(tree.index)[1]
            choices = [chosen] + [i for i in choices if i != chosen]
        return [tree.continuation(i) for i in choices[:2]]

    def _source(self):
        tree = self.study
        if not tree.active and tree.review.responding:
            return "Ответ Stockfish"
        if tree.transient:
            return "Stockfish"
        if tree.active:
            if tree.index > tree.review.length:
                return "Мой вариант"
            return "Развилка" if tree.index == tree.review.ply - 1 else "Своя линия"
        if tree.review.branch == 0:
            return "Сравнение"
        return "Партия"
