"""Descriptive statistics over a single player's completed engine reports."""

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from statistics import median

from .accounts import PLATFORMS
from .catalog import SIDES, Match, result_for
from .explanations import MOTIFS
from .game import CATEGORIES, clock_label, time_label
from .grading import ERRORS, LABELS, PROVISIONAL, UNRATED, badge
from .records import Record

PHASES = ("Дебют", "Миттельшпиль", "Эндшпиль")
EVENTS = {
    "allowed": LABELS["allowed"][0], "missed": LABELS["missed"][0],
    "fork": MOTIFS["fork"], "material": MOTIFS["material"],
    "discovery": MOTIFS["discovery"], "attack": "Прямое нападение",
    "capture": MOTIFS["capture"], "checking": MOTIFS["checking"],
    "promotion": MOTIFS["promotion"], "draw": MOTIFS["draw"],
    "unknown": "Мотив не определён",
}


def clock_band(seconds):
    if seconds is None:
        return "Без часов"
    if seconds < 10:
        return "До 10 с"
    if seconds < 30:
        return "10–29 с"
    if seconds < 60:
        return "30–59 с"
    if seconds < 180:
        return "1–3 мин"
    return "От 3 мин"


def fraction(count, total):
    return round(100 * count / total, 2) if total else None


@dataclass(frozen=True, slots=True)
class Sample:
    game: Match
    side: str
    record: Record

    @property
    def result(self):
        return result_for(self.side, self.game.score)

    def expected(self, ply):
        value = self.record.scores[ply].expected_white
        return value if self.side == "w" else 100 - value


@dataclass(frozen=True, slots=True)
class Source:
    sample: Sample
    ply: int
    drop: float | None = field(init=False, compare=False)

    def __post_init__(self):
        # The same immutable source participates in several breakdowns.
        record = self.sample.record
        own = self.ply and record.scores and record.line.points[self.ply - 1].turn == self.sample.side
        object.__setattr__(self, "drop", record.scores[self.ply].drop if own else None)

    @property
    def game_id(self):
        return self.sample.game.id

    @property
    def point(self):
        return self.sample.record.line.points[self.ply - 1] if self.ply else None

    @property
    def score(self):
        values = self.sample.record.scores
        return values[self.ply] if values else None

    def row(self):
        game = self.sample.game
        row = game.row(self.sample.side, self.sample.record, False)
        point, score = self.point, self.score
        own = point and point.turn == self.sample.side
        row.update(ply=self.ply, move=point.title if point else "Начало",
                   timeBefore=clock_label(point.clock) if own else "", loss=self.drop,
                   grade=dict(badge(score.category), status=score.status) if score and own and score.category else {},
                   mate=score.mate if score and own else "", reportId=self.sample.record.report_id,
                   expected=self.sample.expected(self.ply) if score else None,
                   value=score.label if score else "")
        return row


def results(sources):
    outcomes = Counter(source.sample.result for source in sources)
    return {"wins": outcomes["win"], "draws": outcomes["draw"], "defeats": outcomes["loss"]}


def measure(sources, threshold):
    values = [s.drop for s in sources if s.drop is not None]
    count = sum(value > threshold for value in values)
    return {"games": len({s.game_id for s in sources}), "total": len(sources), "n": len(values),
            "median": median(values) if values else None, "above": count,
            "share": fraction(count, len(values))}


class Repetitions:
    """Partition a completed scan, counting games independently of the visible rows."""

    def __init__(self, own, evidence, errors=ERRORS, phase="", repeat_only=False):
        groups = defaultdict(list)
        games = set()
        for source in own:
            category = source.score.category
            if category not in errors or (phase and source.point.phase != phase):
                continue
            motif = evidence[source.game_id, source.ply]
            key = category if category in ("allowed", "missed") else motif or "unknown"
            groups[key].append(source)
            games.add(source.game_id)
        self.total = sum(map(len, groups.values()))
        self.games = len(games)
        self.links = groups
        self.rows = []
        for key, title in EVENTS.items():
            if key not in groups:
                continue
            sources = groups[key]
            count = len({source.game_id for source in sources})
            if repeat_only and (count < 2 or key == "unknown"):
                continue
            self.rows.append({"key": key, "title": title, "total": len(sources), "games": count})
        # Stable ties use the fixed order of EVENTS, regardless of archive order.
        self.rows.sort(key=lambda row: (row["key"] == "unknown", -row["games"], -row["total"]))


class Statistics:
    def __init__(self, samples, threshold, advantage, split):
        self.threshold = threshold
        self.links = {}
        self.groups = defaultdict(lambda: defaultdict(list))
        self.own = []
        self.reached = []
        self.mates = defaultdict(list)
        self.missing = []
        self.split = split
        self.missing_time = 0
        self.complete = 0
        self.sources = []
        for sample in samples:
            self.sources.append(Source(sample, 0))
            if not sample.record.report_id:
                continue
            self.complete += 1
            self._collect(sample, advantage, split)
        self.summary = self._summary(len(self.sources))

    def _collect(self, sample, advantage, split):
        record, game = sample.record, sample.game
        for ply, score in enumerate(record.scores):
            if not score.terminal and sample.expected(ply) >= advantage:
                self.reached.append(Source(sample, ply))
                break
        category = CATEGORIES.get(game.category, "")
        control = time_label(game.control)
        time_group = f"{category} · {control}" if category else control
        for ply, point in enumerate(record.line.points, 1):
            if point.turn != sample.side:
                continue
            source = Source(sample, ply)
            self.own.append(source)
            if point.clock is None:
                self.missing_time += 1
            if source.score.mate:
                self.mates[source.score.mate].append(source)
            elif source.drop is None:
                self.missing.append(source)
            self.groups["platform"][PLATFORMS[game.platform]].append(source)
            self.groups["color"][SIDES[sample.side]].append(source)
            self.groups["time"][time_group].append(source)
            self.groups["stage"][point.phase].append(source)
            self.groups["clock"][clock_band(point.clock)].append(source)
            self.groups["month"][game.month or "Без даты"].append(source)
            if split and game.month:
                self.groups["period"]["earlier" if game.month < split else "later"].append(source)

    def _register(self, key, label, sources, numeric=True):
        counted = [s for s in sources if s.drop is not None] if numeric else sources
        self.links[key] = (label, counted)
        row = {"key": key, "title": label, **measure(sources, self.threshold)}
        if numeric:
            self.links[key + "/above"] = (
                f"{label} · свыше {self.threshold:g} п.п.",
                [s for s in counted if s.drop > self.threshold])
        return row

    def _categories(self):
        counts = Counter(s.score.category or "missing" for s in self.own)
        graded = sum(n for key, n in counts.items() if key not in UNRATED)
        rows = [dict(badge(key), total=counts[key],
                     share=None if key in UNRATED else fraction(counts[key], graded))
                for key in LABELS if key not in PROVISIONAL | {"pending", "edge", "disputed"} or counts[key]]
        return {"rows": rows, "graded": graded, "excluded": len(self.own) - graded,
                "provisional": sum(counts[k] for k in PROVISIONAL),
                "coverage": fraction(graded, len(self.own))}

    def categories(self, selected):
        """Keep chronological order within each game, even for multiple labels."""
        data = self.summary["categories"]
        keys = selected or (LABELS.keys() - UNRATED)
        sources = [s for s in self.own if (s.score.category or "missing") in keys]
        counted = sum(row["total"] for row in data["rows"] if row["rated"] and row["key"] in keys)
        names = [row["title"] for row in data["rows"] if row["key"] in selected]
        title = " + ".join(names) if names else "Все с категорией"
        statuses_only = not (keys - UNRATED)
        return {"title": title, "total": len(sources), "graded": counted, "statusesOnly": statuses_only,
                "share": None if statuses_only else fraction(counted, data["graded"])}, sources

    def _summary(self, size):
        total = self._register("all", "Все ходы игрока", self.own)
        self._register("missing", "Без оценки", self.missing, False)
        self._register("mates", "Все матовые линии", [s for s in self.own if s.score.mate], False)
        self._register("games", "Все партии выборки", self.sources, False)
        self._register("unreviewed", "Без полного отчёта",
                       [s for s in self.sources if not s.sample.record.report_id], False)
        reached = self._register("reached", "Преимущество достигнуто", self.reached, False)
        reached.update(results(self.reached))
        for key, name in (("win", "Победы"), ("draw", "Ничьи"), ("loss", "Поражения")):
            self._register("reached/" + key, "После преимущества · " + name,
                           [s for s in self.reached if s.sample.result == key], False)
        months = sorted({s.sample.game.month for s in self.sources if s.sample.game.month})
        periods = {"earlier": [m for m in months if m < self.split],
                   "later": [m for m in months if m >= self.split]}
        ordered = {"period": list(periods),
                   "clock": ["До 10 с", "10–29 с", "30–59 с", "1–3 мин", "От 3 мин", "Без часов"],
                   "stage": PHASES, "color": ["Белые", "Чёрные"]}
        sections = []
        for group, label in (("period", "Сравнение периодов"), ("color", "Цвет фигур"),
                             ("stage", "Стадия"), ("clock", "Остаток времени перед ходом"),
                             ("time", "Контроль времени"), ("month", "Месяц"),
                             ("platform", "Площадки")):
            data = self.groups[group]
            if not data and not (group == "period" and all(periods.values())):
                continue
            names = ordered.get(group, sorted(data, reverse=group == "month"))
            rows = []
            for name in names:
                if group == "period":
                    span = periods[name]
                    if span:
                        title = span[0] if len(span) == 1 else f"{span[0]} – {span[-1]}"
                        rows.append(self._register("period/" + name, title, data[name]))
                elif name in data:
                    rows.append(self._register(group + "/" + name, name, data[name]))
            sections.append({"key": group, "title": label, "rows": rows})
        mates = [self._register("mate/" + key, key, self.mates[key], False)
                 for key in ("Мат упущен", "Мат допущен", "Другие матовые линии")]
        return {"size": size, "complete": self.complete, "total": total, "reached": reached,
                "categories": self._categories(), "groups": sections, "mates": mates, "missing": len(self.missing), "months": months,
                "mateCount": sum(row["total"] for row in mates), "missingTime": self.missing_time}
