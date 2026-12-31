"""UCI protocol invariants for the grade verification worker."""

import asyncio
import unittest
from contextlib import asynccontextmanager
from dataclasses import replace
from threading import Event
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import chess
import chess.engine
from test_checks import control
from test_grading_v2 import position
from test_insights import PROFILE

from chess_analyze.check_store import Target
from chess_analyze.checks import run_checks, search_root
from chess_analyze.engine import EngineError, cancellable


def line(move, cp=100, **flags):
    return dict(pv=[move], score=chess.engine.PovScore(chess.engine.Cp(cp), chess.WHITE),
                wdl=chess.engine.PovWdl(chess.engine.Wdl(610, 375, 15), chess.WHITE),
                nodes=80_000, depth=16, **flags)


def search(choice, *lines):
    process = MagicMock()
    process.__enter__.return_value = process
    process.__aiter__.return_value = lines
    process.wait = AsyncMock(return_value=SimpleNamespace(move=choice))
    return process


class SearchTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        board, played, *_ = position()
        self.target = Target(1, board, played, "test")
        self.profile = control().profile
        self.played = played
        self.best = board.parse_san("c4")

    async def test_free_bestmove_then_two_distinct_single_root_searches_with_clean_state(self):
        best, played = self.best, self.played
        engine = SimpleNamespace(analysis=AsyncMock(side_effect=[
            search(best, line(played, 130)),  # final bestmove overrides a stale PV
            search(best, line(best, 117), line(best, 870, upperbound=True)),
            search(played, line(played, -600, lowerbound=True), line(played, 61)),
        ]))
        result = await search_root(engine, self.target, self.profile)
        self.assertEqual((result.best.cp, result.played.cp), (117, 61))
        self.assertTrue(result.valid_for(self.target.board, played))
        calls = engine.analysis.await_args_list
        self.assertEqual([call.kwargs.get("root_moves") for call in calls], [None, [best], [played]])
        self.assertEqual(len({call.kwargs["game"] for call in calls}), 3)
        for call in calls:
            self.assertIs(call.args[0], self.target.board)
            self.assertEqual(call.args[1].nodes, 90_000)

    async def test_played_match_only_requires_one_restricted_search(self):
        played = self.played
        engine = SimpleNamespace(analysis=AsyncMock(side_effect=[
            search(played), search(played, line(played))]))
        result = await search_root(engine, self.target, self.profile)
        self.assertIsNone(result.played)
        self.assertTrue(result.valid_for(self.target.board, played))
        self.assertEqual(engine.analysis.await_count, 2)

    async def test_bounds_missing_wdl_wrong_move_and_illegal_bestmove_fail_closed(self):
        best, played = self.best, self.played
        for process in [search(best), search(best, line(best, lowerbound=True)),
                        search(best, line(best, upperbound=True)), search(best, {"pv": [best]}),
                        search(played, line(best)), search(played, line(played))]:
            engine = SimpleNamespace(analysis=AsyncMock(side_effect=[search(best), process]))
            with self.assertRaises(EngineError):
                await search_root(engine, self.target, self.profile)
        for invalid in [None, chess.Move.from_uci("a1h8"), chess.Move.null()]:
            engine = SimpleNamespace(analysis=AsyncMock(return_value=search(invalid)))
            with self.assertRaises(EngineError):
                await search_root(engine, self.target, self.profile)

    async def test_an_interactive_probe_has_priority_and_a_stop_never_starts_another_search(self):
        engine = SimpleNamespace(analysis=AsyncMock())
        priority, stop = Event(), Event()
        priority.set()
        task = asyncio.create_task(cancellable(search_root(engine, self.target, self.profile, priority), stop))
        await asyncio.sleep(.075)
        self.assertFalse(task.done())
        stop.set()
        self.assertEqual(await asyncio.wait_for(task, 1), "stopped")
        engine.analysis.assert_not_called()

    async def test_mismatch_refused_before_any_worker_events(self):
        @asynccontextmanager
        async def changed(path, budget):
            yield None, replace(self.profile, networks=("another.nnue",))

        events = []
        with patch("chess_analyze.checks.stockfish", changed), self.assertRaisesRegex(EngineError, "сборкой"):
            await run_checks("", PROFILE, self.profile.budget, [self.target],
                             lambda *args: events.append(args), None)
        self.assertEqual(events, [])
