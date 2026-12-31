"""Local UCI engine. No database or GUI calls on the search thread."""

import asyncio
import json
import os
import subprocess
import sys
from collections.abc import Callable
from contextlib import asynccontextmanager
from dataclasses import asdict, dataclass
from hashlib import file_digest, sha256
from pathlib import Path
from threading import Event

import chess
import chess.engine
import chess.pgn


class EngineError(Exception):
    pass


@dataclass(frozen=True)
class Budget:
    MAX_NODES = 10_000_000
    nodes: int = 100_000
    threads: int = 1
    hash_mb: int = 64

    def __post_init__(self):
        if not (1_000 <= self.nodes <= self.MAX_NODES and 1 <= self.threads <= 16
                and 16 <= self.hash_mb <= 1024):
            raise ValueError("Недопустимый лимит поиска.")


@dataclass(frozen=True)
class Profile:
    name: str
    build: str
    networks: tuple[str, ...]
    budget: Budget
    method: int = 1

    def as_json(self):
        return json.dumps(asdict(self), ensure_ascii=False, sort_keys=True)

    @classmethod
    def from_json(cls, raw, expected_key, *, budget_type=Budget):
        """Only attribute a saved search to a profile matching its stored key."""
        try:
            data = json.loads(raw)
            if (not isinstance(data["networks"], list)
                    or not all(isinstance(s, str) for s in data["networks"])
                    or not {"nodes", "threads", "hash_mb"}.issubset(data["budget"])):
                return None
            data["networks"] = tuple(data["networks"])
            data["budget"] = budget = budget_type(**data["budget"])
            profile = cls(**data)
            if (not all(isinstance(s, str) and s.strip() for s in (profile.name, profile.build))
                    or not all(type(n) is int for n in (profile.method, budget.nodes, budget.threads, budget.hash_mb))
                    or profile.key != expected_key):
                return None
            return profile
        except (ValueError, KeyError, TypeError, RecursionError):
            return None

    @property
    def key(self):
        return sha256(self.as_json().encode()).hexdigest()

    @property
    def engine_key(self):
        """Engine compatibility ignores the display name and adjustable limits."""
        return json.dumps([self.build, self.networks, self.method])


@dataclass(frozen=True)
class Evaluation:
    fen: str
    wdl: tuple[int, int, int]
    cp: int | None = None
    mate: int | None = None
    terminal: str = ""
    pv: tuple[str, ...] = ()
    depth: int = 0
    nodes: int = 0

    @property
    def label(self) -> str:
        if self.terminal:
            return self.terminal.replace("1/2-1/2", "½–½").replace("-", "–")
        if self.mate is not None:
            return f"#{self.mate:+}"
        return f"{self.cp / 100:+.2f}".replace(".", ",")

    @property
    def plot(self) -> float:
        if self.cp is not None:
            return self.cp / 100
        return float(12 * ((self.wdl[0] > self.wdl[2]) - (self.wdl[0] < self.wdl[2])))

    @classmethod
    def from_dict(cls, data):
        if (not isinstance(data, dict) or not isinstance(data.get("wdl"), (list, tuple))
                or not isinstance(data.get("pv", ()), (list, tuple))):
            raise TypeError("Повреждены данные позиции")
        return cls(**{**data, "wdl": tuple(data["wdl"]), "pv": tuple(data.get("pv", ()))})


def loss(before: Evaluation | None, after: Evaluation | None, move: str, side: str) -> float | None:
    if before is None or after is None or not before.pv:
        return None
    if move == before.pv[0]:
        return 0.0
    # In a 1000-game WDL distribution, 20 half-points equal one percentage point.
    idx = 0 if side == "w" else 2
    delta = (2 * (before.wdl[idx] - after.wdl[idx]) + before.wdl[1] - after.wdl[1])
    return max(0, delta) / 20


def signature(path, networks=()):
    """Cheap cache guard. The definitive profile is hashed on every engine launch."""
    if not path:
        return None
    try:
        file = Path(path)
        stat = file.stat()
        parts = [path, stat.st_size, stat.st_mtime_ns]
        for network in networks:
            external = file.parent / network.split(":", 1)[0]
            if external.is_file():
                stat = external.stat()
                parts.extend([str(external), stat.st_size, stat.st_mtime_ns])
        return parts
    except OSError:
        return None


def file_hash(path: Path) -> str:
    with path.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def profile_for(engine, path: Path, budget: Budget) -> Profile:
    networks = []
    for key in ("EvalFile", "EvalFileSmall"):
        if key in engine.options:
            name = engine.options[key].default or ""
            network_path = path.parent / name
            if network_path.is_file():
                name += ":" + file_hash(network_path)
            networks.append(name)
    return Profile(engine.id.get("name", path.name), file_hash(path), tuple(networks), budget)


@asynccontextmanager
async def stockfish(path: Path, budget: Budget):
    path = path.expanduser().resolve(strict=True)
    if not path.is_file() or not os.access(path, os.X_OK):
        raise EngineError("Выберите исполняемый файл Stockfish.")
    kwargs = {"creationflags": subprocess.CREATE_NO_WINDOW} if os.name == "nt" else {}
    if sys.platform.startswith("linux") and getattr(sys, "frozen", False):
        env = os.environ.copy()
        env.pop("LD_LIBRARY_PATH", None)
        if "LD_LIBRARY_PATH_ORIG" in env:
            env["LD_LIBRARY_PATH"] = env["LD_LIBRARY_PATH_ORIG"]
        kwargs["env"] = env
    async with asyncio.timeout(12):
        transport, engine = await chess.engine.UciProtocol.popen(str(path), cwd=str(path.parent), **kwargs)
    initialized = False
    try:
        # Keep the transport even if navigation cancels the UCI handshake.
        async with asyncio.timeout(12):
            await engine.initialize()
        initialized = True
        if "UCI_ShowWDL" not in engine.options:
            raise EngineError("Движок не поддерживает UCI_ShowWDL. Выберите современную сборку Stockfish.")
        async with asyncio.timeout(10):
            await engine.configure({"Threads": budget.threads, "Hash": budget.hash_mb, "UCI_ShowWDL": True})
            await engine.ping()
        yield engine, profile_for(engine, path, budget)
    finally:
        try:
            if initialized and not engine.returncode.done():
                async with asyncio.timeout(1.5):
                    await engine.quit()
        except (TimeoutError, chess.engine.EngineTerminatedError, BrokenPipeError, ProcessLookupError):
            pass
        finally:
            transport.close()
            # Do not let asyncio.run shut down the loop before child exit is reaped.
            if not engine.returncode.done():
                try:
                    async with asyncio.timeout(1):
                        await asyncio.shield(engine.returncode)
                except TimeoutError:
                    pass


def terminal_eval(board: chess.Board) -> Evaluation | None:
    outcome = board.outcome()
    if not outcome:
        return None
    wdl = {chess.WHITE: (1000, 0, 0), chess.BLACK: (0, 0, 1000), None: (0, 1000, 0)}
    return Evaluation(board.fen(), wdl[outcome.winner], terminal=outcome.result())


async def evaluate(engine, board: chess.Board, budget: Budget, *, fresh=False, restrict=None) -> Evaluation | None:
    if terminal := terminal_eval(board):
        return terminal
    last = None
    # A distinct game token forces UCI ucinewgame before each control search.
    options = {"game": object()} if fresh else {}
    if restrict is not None:
        options["root_moves"] = [restrict]
    async with asyncio.timeout(120):
        with await engine.analysis(board, chess.engine.Limit(nodes=budget.nodes), **options) as search:
            async for info in search:
                if info.get("upperbound") or info.get("lowerbound"):
                    continue
                if "score" in info and "wdl" in info and info.get("pv"):
                    last = info
            if fresh and last and (await search.wait()).move != last["pv"][0]:
                return None
    if not last:
        return None
    return from_info(board, last)


def from_info(board, last):
    score, wdl = last["score"].white(), last["wdl"].white()
    return Evaluation(board.fen(), (wdl.wins, wdl.draws, wdl.losses),
                      cp=score.score(), mate=score.mate(),
                      pv=tuple(m.uci() for m in last["pv"]),
                      depth=last.get("depth", 0), nodes=last.get("nodes", 0))


async def candidates(engine, board, budget, forced=None):
    """Use a separate search for a requested move outside MultiPV."""
    if terminal := terminal_eval(board):
        return [terminal]
    count = 1 if forced else min(3, board.legal_moves.count())
    options = {"root_moves": [forced]} if forced else {}
    latest, full = {}, []
    async with asyncio.timeout(120):
        with await engine.analysis(board, chess.engine.Limit(nodes=budget.nodes),
                                   multipv=count, **options) as search:
            async for info in search:
                if info.get("upperbound") or info.get("lowerbound"):
                    continue
                if "score" in info and "wdl" in info and info.get("pv"):
                    rank = info.get("multipv", 1)
                    latest[rank] = from_info(board, info)
                    if rank == count and len(latest) == count:
                        complete = [latest[i] for i in sorted(latest)]
                        if len({ev.depth for ev in complete}) == 1 and len({ev.pv[0] for ev in complete}) == count:
                            full = complete
    # A node limit can interrupt a new iteration between two PVs. Keep the
    # last complete ranking rather than combining ranks from different depths.
    if full:
        return full
    lines = []
    for rank in sorted(latest):
        ev = latest[rank]
        if all(line.pv[0] != ev.pv[0] for line in lines):
            lines.append(ev)
    if not lines:
        raise EngineError("Движок не вернул линий с оценкой WDL.")
    return lines


async def background_evaluation(engine, board, budget, priority):
    """Yield the CPU to interactive MultiPV, then retry only this position."""
    if priority is None:
        return await evaluate(engine, board, budget)
    while True:
        while priority.is_set():
            await asyncio.sleep(0.05)
        search = asyncio.create_task(evaluate(engine, board, budget))
        try:
            while not search.done() and not priority.is_set():
                await asyncio.wait({search}, timeout=0.05)
            if search.done():
                return search.result()
        finally:
            if not search.done():
                search.cancel()
                await asyncio.gather(search, return_exceptions=True)


async def run_game(engine, game, budget, completed, stop, send, priority=None):
    board = game.board()
    missing = 0
    for ply, move in enumerate([None, *game.mainline_moves()]):
        if move is not None:
            board.push(move)
        if stop.is_set():
            return "stopped"
        if ply in completed:
            continue
        ev = await background_evaluation(engine, board, budget, priority)
        if ev:
            send("position", (ply, ev))
        else:
            missing += 1
    return "incomplete" if missing else "complete"


async def _run(path, budget, game, cached, stop, send, priority):
    async with stockfish(path, budget) as (engine, profile):
        send("profile", profile)
        if game is None:
            return "verified"
        completed = cached.get(profile.key, set())
        if len(completed) == sum(1 for _ in game.mainline_moves()) + 1:
            return "cached"
        return await run_game(engine, game, budget, completed, stop, send, priority)


async def analyse(path: Path, budget: Budget, game: chess.pgn.Game | None,
                  cached: dict[str, set[int]], stop: Event, send: Callable, priority=None) -> str:
    return await cancellable(_run(path, budget, game, cached, stop, send, priority), stop)


async def cancellable(work, stop: Event) -> str:
    """Cancel even a long search without waiting for the next depth or cross-thread I/O."""
    task = asyncio.create_task(work)
    try:
        while not task.done():
            if stop.is_set():
                task.cancel()
                break
            await asyncio.wait({task}, timeout=0.05)
        return await task
    except asyncio.CancelledError:
        return "stopped"
    except TimeoutError as exc:
        raise EngineError("Stockfish не ответил вовремя. Проверьте путь и лимит поиска.") from exc
    except (OSError, chess.engine.EngineError) as exc:
        if stop.is_set():
            return "stopped"
        raise EngineError(f"Движок недоступен. Проверьте файл Stockfish в настройках. {exc}") from exc
