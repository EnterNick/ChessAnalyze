"""Shared filters. Resolve the player's identity before applying personal filters."""

from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime

from .accounts import LOCAL, MY_GAMES, PLATFORMS, account, split_account
from .engine import Profile
from .game import CATEGORIES, SCORES, side_of, time_label
from .library import format_date

SIDES = {"w": "Белые", "b": "Чёрные"}
OUTCOMES = {"win": "Победа", "draw": "Ничья", "loss": "Поражение"}


def result_for(side, score):
    if not side:
        return ""
    if score == "1/2-1/2":
        return "draw"
    return "win" if (side == "w") == (score == "1-0") else "loss"


def exact_time(control):
    # A zero increment is often omitted by Chess.com.
    return control + "+0" if control.isascii() and control.isdecimal() and len(control) <= 7 else control


def month_of(timestamp):
    if not timestamp:
        return ""
    try:
        return datetime.fromtimestamp(timestamp, UTC).strftime("%Y/%m")
    except (ValueError, OverflowError, OSError):
        return ""


@dataclass(frozen=True, slots=True)
class Match:
    id: int
    white: str
    black: str
    end_time: int
    score: str
    control: str
    category: str
    local: bool
    owner: str
    month: str
    platform: str
    white_id: str
    black_id: str
    external_id: str

    @property
    def title(self):
        return f"{self.white} — {self.black}"

    def opponent(self, side):
        return self.black if side == "w" else self.white if side == "b" else self.title

    def perspective(self, player, choices, linked):
        if player == MY_GAMES:
            player = linked.get(self.platform, "")
            if not player:
                return ""
        site, uid = split_account(player)
        if site and site != self.platform:
            return ""
        if self.local and self.id in choices:
            return choices[self.id]
        return side_of(uid, self.white_id, self.black_id)

    def matches(self, filters, side):
        if filters.get("platform") and self.platform != filters["platform"]:
            return False
        start, end = filters["first"], filters["last"]
        if (start or end) and (not self.month or self.month < start or (end and self.month > end)):
            return False
        if filters["side"] and filters["side"] != side:
            return False
        if filters["result"] and filters["result"] != result_for(side, self.score):
            return False
        if filters["opponent"].casefold() not in self.opponent(side).casefold():
            return False
        return not filters["control"] or filters["control"] in ("t:" + exact_time(self.control), "c:" + self.category)

    def row(self, side, record, selected):
        return {
            "platform": self.platform, "site": PLATFORMS[self.platform],
            "id": self.id, "white": self.white, "black": self.black, "title": self.title,
            "opponent": self.opponent(side), "side": side, "local": self.local,
            "color": SIDES.get(side, ""), "month": self.month,
            "result": OUTCOMES.get(result_for(side, self.score), ""), "score": SCORES.get(self.score, ""),
            "date": format_date(self.end_time), "time": time_label(self.control),
            "category": CATEGORIES.get(self.category, ""), "selected": selected,
            "reviewed": bool(record and record.report_id), "opening": record.line.opening if record else "",
            "plies": len(record.line.points) if record else 0,
        }


def matches(db):
    rows = db.execute("""SELECT id,white,black,end_time,result,control,category,platform,owner,
                white_id,black_id,external_id FROM games
                WHERE source!='demo' ORDER BY end_time DESC,id DESC""")
    return [Match(r["id"], r["white"], r["black"], r["end_time"], r["result"], r["control"] or "",
                  r["category"] or "", r["platform"] == LOCAL, r["owner"], month_of(r["end_time"]),
                  r["platform"], r["white_id"], r["black_id"], r["external_id"]) for r in rows]


def players(games, accounts):
    counts, names = Counter(), {}
    seen = set()
    for game in games:
        if game.external_id:
            ref = game.platform, game.external_id
            if ref in seen:
                continue
            seen.add(ref)
        for uid, name in ((game.white_id, game.white), (game.black_id, game.black)):
            key = account(game.platform, uid)
            if key:
                counts[key] += 1
                names.setdefault(key, name)
    ordered = dict.fromkeys(accounts + [key for key, _ in counts.most_common()])
    return [{"key": key, "name": names[key], "site": split_account(key)[0], "count": counts[key],
             "label": f"{PLATFORMS[split_account(key)[0]]} · {names[key]}"}
            for key in ordered if key in names]


def controls(games):
    times = sorted({exact_time(game.control) for game in games if game.control and game.control not in ("?", "-")}, key=lambda t: (len(t), t))
    categories = {game.category for game in games}
    return ([{"key": "c:" + key, "label": name} for key, name in CATEGORIES.items() if key in categories]
            + [{"key": "t:" + t, "label": time_label(t)} for t in times])


def profiles(db):
    rows = db.execute("""SELECT r.profile_key,r.profile,max(r.updated) AS recent FROM reports r
        JOIN games g ON g.id=r.game_id WHERE g.source!='demo' AND r.status='complete'
        GROUP BY r.profile_key, r.profile ORDER BY recent DESC""")
    result = []
    seen = set()
    for key, raw, _ in rows:
        profile = Profile.from_json(raw, key)
        if not profile or key in seen:
            continue
        seen.add(key)
        b = profile.budget
        amount = f"{b.nodes:,}".replace(",", " ")
        label = (f"{profile.name} · {amount} узл. · {b.threads} пот. · {b.hash_mb} МиБ"
                 f" · WDL {profile.method}")
        result.append({"key": key, "label": label})
    names = Counter(item["label"] for item in result)
    for item in result:
        if names[item["label"]] > 1:
            item["label"] += " · " + item["key"][:6]
    return result
