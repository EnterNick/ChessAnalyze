"""Agreement, search limits, persistence and consistent consumption of one check."""

import io
import json
import random
import unittest
from dataclasses import replace
from threading import Event

import chess
import chess.pgn
from test_grading_v2 import evaluation, position
from test_insights import PROFILE, add_report
from test_variations import entry

from chess_analyze.analytics import Repetitions, Sample, Statistics
from chess_analyze.catalog import matches
from chess_analyze.check_store import check_rows, load_checks, plan_checks, save_check, targets
from chess_analyze.checks import Check, CheckBudget, assess, automatic_plies, next_budget
from chess_analyze.comparison import compare_reports
from chess_analyze.engine import Budget, Profile, terminal_eval
from chess_analyze.export import annotated_pgn
from chess_analyze.game import fingerprint, parse_pgn
from chess_analyze.grading import CLASSIC, RULES
from chess_analyze.library import Library
from chess_analyze.motifs import read_evidence, scan
from chess_analyze.records import load_record
from chess_analyze.review import Review

TEXT = '[White "Alice"]\n[Black "Bob"]\n[Result "1-0"]\n\n1. e4 1-0\n'


def control(earlier=(), *, severe=False):
    board = chess.Board()
    profile = replace(PROFILE, budget=next_budget(PROFILE.budget, earlier))
    best = evaluation(board, 400 if severe else 115, 85, True, ("c2c4", "e7e5"))
    played = evaluation(board, -200 if severe else 78, 5 if severe else 64, True,
                        ("e2e4", "c7c5", "g1f3"))
    return Check(profile, best, played)


class CheckTests(unittest.TestCase):
    def test_confirm_disagree_and_resolve_only_by_two_consecutive_matches(self):
        data = position()
        first = control()
        confirmed = assess(*data, checks=[first])
        self.assertEqual((confirmed.result.status, confirmed.result.category), ("confirmed", "inaccuracy"))
        self.assertEqual(confirmed.effective.before, first.best)
        self.assertEqual(confirmed.effective.after.pv, ("c7c5", "g1f3"))
        self.assertEqual(confirmed.effective.after.fen, data[-1].fen)
        self.assertEqual(confirmed.result.drop, 21)
        first = control(severe=True)
        for previous in [(first,), (first, first), (first, control((first,)))]:
            choice = assess(*data, checks=previous)
            self.assertEqual(choice.result.category, "disputed")
            self.assertEqual(choice.effective.before, data[-2])
        second = control((first,), severe=True)
        decision = assess(*data, checks=[first, second])
        self.assertEqual((decision.result.status, decision.result.category), ("confirmed", "blunder"))
        self.assertEqual([x.nodes for x in decision.readings], [0, 90_000, 300_000])
        self.assertEqual(decision.effective.before, second.best)
        self.assertEqual(assess(*data, checks=[first, second], rules=CLASSIC),
                         assess(*data, rules=CLASSIC))

    def test_two_neutral_readings_keep_their_source_without_entering_counters(self):
        board = chess.Board()
        a = evaluation(board, 840, 100, True, ("c2c4",))
        b = evaluation(board, 360, 100, True, ("e2e4", "e7e5"))
        first = Check(control().profile, a, b)
        second = replace(first, profile=control((first,)).profile)
        result = assess(*position(), checks=(first, second))
        self.assertEqual((result.result.key, result.result.status), ("edge", "neutral"))
        self.assertFalse(result.result.badge()["rated"])
        self.assertEqual(result.effective.nodes, 300_000)

    def test_reversed_forced_scores_and_incomplete_searches_cannot_confirm(self):
        check = control()
        for score in [replace(check.played, cp=130), replace(check.played, wdl=(800, 200, 0))]:
            result = assess(*position(), checks=[replace(check, played=score)])
            self.assertEqual(result.result.key, "disputed")
            self.assertEqual(result.readings[1].result.reason, "reversed")
        for score in [
                None, replace(check.played, nodes=0), replace(check.played, depth=0),
                replace(check.played, pv=()), replace(check.played, pv=("e2e4", "h8a1")),
                replace(check.played, pv=("e2e4", "0000")), replace(check.played, wdl=(1, 0, 0)),
                replace(check.played, fen=""), replace(check.played, pv=("d2d4",)),
                replace(check.played, cp=None, mate=1)]:
            choice = assess(*position(), checks=[replace(check, played=score)])
            self.assertEqual(choice, assess(*position()))
        best = replace(check, best=check.played, played=None)
        self.assertEqual(assess(*position(best=True, first=64.1), checks=[best]).result.status, "confirmed")
        self.assertFalse(replace(best, played=best.best).valid_for(*position()[:2]))

    def test_forced_line_that_escapes_a_mate_or_mates_faster_never_confirms(self):
        for white in (True, False):
            board, move, a, b = position(white=white)
            sign = 1 if white else -1
            played = replace(a, pv=(move.uci(),))

            def mate(ev, n):
                return replace(ev, mate=n * sign, cp=None,
                               wdl=(1000, 0, 0) if n * sign > 0 else (0, 0, 1000))

            for best, alternative in ((mate(a, 5), mate(played, 4)), (mate(a, -2), played),
                                      (mate(a, -3), mate(played, -4)), (a, mate(played, 4))):
                check = Check(control().profile, best, alternative)
                result = assess(board, move, a, b, checks=(check,))
                self.assertEqual(result.readings[-1].result.reason, "reversed")
                self.assertEqual(result.result.key, "disputed")

    def test_mate_distance_from_the_movers_root_and_exact_stalemate(self):
        for white in (True, False):
            board, move, a, b = position(white=white)
            sign = 1 if white else -1
            for mate in (sign * 4, -sign * 3):
                root = replace(a, cp=None, mate=mate, pv=(move.uci(),),
                               wdl=(1000, 0, 0) if mate > 0 else (0, 0, 1000))
                check = Check(control().profile, root)
                self.assertTrue(check.valid_for(board, move))
                _, after = check.pair(board, move)
                self.assertEqual(after.mate, mate - sign if mate * sign > 0 else mate)
                self.assertEqual(after.fen, b.fen)
        board = chess.Board("k7/8/1QK5/8/8/8/8/8 w - - 0 1")
        for san, expected in (("Qc7", "1/2-1/2"), ("Qb7#", "1-0")):
            move = board.parse_san(san)
            ev = evaluation(board, 10, 50, True, (move.uci(),))
            if expected == "1-0":
                ev = replace(ev, mate=1, cp=None, wdl=(1000, 0, 0))
            check = Check(control().profile, ev)
            self.assertTrue(check.valid_for(board, move))
            _, after = check.pair(board, move)
            board.push(move)
            self.assertEqual(after, terminal_eval(board))
            self.assertEqual(after.terminal, expected)
            board.pop()

    def test_budget_is_user_scaled_bounded_and_never_part_of_a_game_profile(self):
        for nodes, first, second in [(30_000, 90_000, 300_000), (1_000_000, 3_000_000, 10_000_000),
                                     (4_000_000, 10_000_000, 30_000_000),
                                     (10_000_000, 20_000_000, 30_000_000)]:
            base = Budget(nodes, threads=4, hash_mb=128)
            budget = next_budget(base)
            self.assertEqual(budget, CheckBudget(first, 1, 128))
            check = replace(control(), profile=replace(PROFILE, budget=budget))
            self.assertEqual(next_budget(base, [check]).nodes, second)
            self.assertIsNone(next_budget(base, [check], automatic=True))
            self.assertIsNone(next_budget(base, [check, check]))
        self.assertIsNone(next_budget(Budget(10_000_000), automatic=True))
        profile = replace(PROFILE, budget=CheckBudget(30_000_000))
        self.assertIsNone(Profile.from_json(profile.as_json(), profile.key))
        self.assertEqual(Profile.from_json(profile.as_json(), profile.key, budget_type=CheckBudget), profile)

    def test_auto_reserves_three_full_searches_and_prioritises_conflict_then_blunder(self):
        rng = random.Random(42)
        game = chess.pgn.Game()
        node, board, values = game, game.board(), {}
        for ply in range(120):
            self.assertFalse(board.is_game_over())
            legal = list(board.legal_moves)
            move = rng.choice(legal)
            # White loses 18 p.p., Black loses 24, then the best move loses 25.
            cp, e = {0: (90, 68), 2: (170, 74), 3: (55, 49)}.get(ply, (0, 50))
            alternative = next((m for m in legal if m != move), move)
            pv = move if ply == 2 else alternative
            values[ply] = evaluation(board, cp, e, True, (pv.uci(),))
            if ply == 58:
                self.assertEqual(automatic_plies(game, values, PROFILE.budget), [])
            if ply == 59:
                self.assertEqual(automatic_plies(game, values, PROFILE.budget), [3])
            if ply == 119:
                break
            node = node.add_variation(move)
            board.push(move)
        self.assertEqual(automatic_plies(game, values, PROFILE.budget), [3, 2])
        self.assertEqual(automatic_plies(game, values, PROFILE.budget, {3}), [2, 1])
        self.assertEqual(automatic_plies(game, values, Budget(10_000_000)), [])


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.lib = Library(":memory:")
        self.addCleanup(self.lib.close)
        self.db = self.lib.db
        self.game_id = self.lib.add_game(entry(TEXT))
        self.game = parse_pgn(TEXT)
        board, move, a, b = position()
        self.values = {0: a, 1: b}
        self.report = add_report(self.lib, self.game_id, TEXT, self.values)
        self.review = Review(self.game)
        self.review.select(1)
        self.review.set_report(self.values)
        self.target, = self.manual().targets

    def manual(self):
        return plan_checks(self.lib, self.game_id, self.report, review=self.review)

    def save(self, check):
        return save_check(self.db, self.game_id, self.report, self.target, check)

    def refresh(self):
        checks = load_checks(self.db, self.report, self.values)
        self.review.set_report(self.values, checks=checks)
        return checks

    def statistics(self, rules=RULES):
        row = self.db.execute("SELECT id, pgn, control, NULL AS data FROM games WHERE id=?",
                              (self.game_id,)).fetchone()
        record, _ = load_record(self.db, row, PROFILE.key, rules=rules)
        sample = Sample(matches(self.db)[0], "w", record)
        return Statistics([sample], 5, 80, "")

    def export(self, comments=True):
        return annotated_pgn(self.game, self.values, "Test", with_comments=comments,
                             rules=self.review.rules, checks=self.review.checks)

    def test_consumers_share_status_and_leave_the_original_report_intact(self):
        second = replace(PROFILE, budget=Budget(300_000))
        other = add_report(self.lib, self.game_id, TEXT, self.values, second)
        stats = self.statistics()
        before = stats.summary["categories"]
        self.assertEqual((before["graded"], before["excluded"], before["provisional"]), (0, 1, 1))
        self.assertEqual(stats.categories({"inaccuracy"})[1], [])
        self.assertEqual(stats.categories({"possible_inaccuracy"})[1][0].drop, 22.7)
        self.assertEqual(Repetitions(stats.own, {}).total, 0)
        self.assertIsNone(plan_checks(self.lib, self.game_id, self.report))
        pgn = self.export()
        self.assertIn("Возможная неточность (предварительно)", pgn)
        self.assertFalse(chess.pgn.read_game(io.StringIO(pgn)).variation(0).nags)
        plain = self.export(False)
        self.assertTrue(self.save(control()))
        with self.assertRaisesRegex(ValueError, "изменились"):
            read_evidence(self.db, stats.sources[0])
        with self.assertRaisesRegex(ValueError, "изменились"):
            self.manual()
        stale = compare_reports(self.lib, self.game_id, self.report, self.review, other)
        self.assertIn("изменился", stale["error"])
        self.assertEqual(self.refresh(), {1: (control(),)})
        self.assertFalse(self.review.can_check)
        self.assertEqual(self.review.details["status"], "confirmed")
        self.assertEqual(self.review.timeline()["totals"][0]["key"], "inaccuracy")
        self.assertEqual(self.review.snapshot()["loss"], 22.7)
        self.assertEqual(self.review.details["drop"], 21)
        self.assertEqual(self.review.reply[1].san, "c5")
        self.assertEqual(self.review.best[1].san, "c4")
        self.assertEqual(self.lib.positions(self.report), self.values)
        self.assertEqual(self.export(False), plain)
        confirmed = self.export()
        self.assertIn("Неточность (подтверждено", confirmed)
        self.assertIn("90000 узлов", confirmed)
        parsed = chess.pgn.read_game(io.StringIO(confirmed))
        self.assertEqual([v.san() for v in parsed.variations], ["e4", "c4"])
        self.assertEqual(parsed.variation(0).eval().white().score(), 79)
        comparison = compare_reports(self.lib, self.game_id, self.report, self.review, other)
        self.assertEqual(comparison["rows"][1][1:], ["Неточность", "Возможная неточность"])
        self.assertIn("Подтверждена", comparison["rows"][-1][1])
        self.assertEqual(comparison["rows"][-1][2], "По отчёту")
        stats = self.statistics()
        self.assertEqual(stats.summary["categories"]["coverage"], 100)
        self.assertEqual(stats.categories({"inaccuracy"})[0]["share"], 100)
        self.assertEqual(stats.categories({"inaccuracy"})[1][0].score.status, "confirmed")
        evidence = scan(self.db, stats.sources, Event())
        self.assertEqual(Repetitions(stats.own, evidence).total, 1)
        self.assertEqual(self.statistics(CLASSIC).own[0].score.category, "blunder")
        self.review.set_report(self.values, rules=CLASSIC, checks=self.review.checks)
        self.assertEqual(self.review.details["key"], "blunder")
        self.assertNotIn("подтверждено", self.export())
        self.assertEqual(self.review.best[1].san, "d4")
        self.assertEqual(len(check_rows(self.db, self.report)), 1)

    def test_second_check_is_deeper_and_does_not_vote_with_the_original(self):
        check = control(severe=True)
        self.assertTrue(self.save(check))
        self.assertFalse(self.save(check))
        self.refresh()
        self.assertTrue(self.review.can_check)
        self.assertEqual(self.review.details["key"], "disputed")
        self.assertEqual(len(self.review.details["readings"]), 2)
        self.assertEqual(self.statistics().summary["categories"]["graded"], 0)
        self.assertIn("Оценки расходятся", self.export())
        self.assertEqual(self.manual().budget.nodes, 300_000)
        self.assertTrue(self.save(control([check])))
        self.refresh()
        self.assertEqual(self.review.details["key"], "disputed")
        self.assertEqual(len(self.review.details["readings"]), 3)
        self.assertFalse(self.review.can_check)
        with self.assertRaisesRegex(ValueError, "недоступна"):
            self.manual()

    def test_other_build_network_hash_budget_threads_and_late_results_are_rejected(self):
        check = control()
        for version in [dict(build="changed"), dict(networks=("net",)), dict(method=2),
                        dict(budget=CheckBudget(90_000, hash_mb=32)),
                        dict(budget=CheckBudget(90_000, threads=2)), dict(budget=CheckBudget(10_000))]:
            self.assertFalse(self.save(replace(check, profile=replace(check.profile, **version))))
        self.assertFalse(self.save(control([check])))
        self.assertFalse(save_check(self.db, self.game_id + 1, self.report, self.target, check))
        self.assertFalse(save_check(self.db, self.game_id, self.report, replace(self.target, source=""), check))
        self.lib.save_position(self.report, 0, replace(self.values[0], cp=126))
        self.assertFalse(self.save(check))
        with self.assertRaisesRegex(ValueError, "изменились"):
            self.manual()
        self.lib.save_position(self.report, 0, self.values[0])
        self.assertTrue(self.save(check))
        self.lib.save_position(self.report, 1, self.values[1])
        self.assertEqual(check_rows(self.db, self.report), ())
        self.assertTrue(self.save(check))
        self.lib.delete_game(self.game_id)
        self.assertFalse(self.save(check))
        self.assertEqual(check_rows(self.db, self.report), ())

    def test_corrupt_rows_are_ignored_and_can_be_recomputed(self):
        check = control()
        self.assertTrue(self.save(check))
        raw = json.loads(check_rows(self.db, self.report)[0][-1])
        wrong_move = dict(raw[1], pv=["a2a3"])
        for bad in ["{", "null", "[null,null]", json.dumps([raw[0], wrong_move]),
                    json.dumps([raw[0], dict(raw[1], pv=[])]), json.dumps([raw[0], None])]:
            self.db.execute("UPDATE move_checks SET searches=?", (bad,))
            self.assertEqual(self.refresh(), {})
            self.assertEqual(self.review.details["key"], "possible_inaccuracy")
            self.assertTrue(self.save(check))
        self.assertEqual(self.refresh(), {1: (check,)})

    def test_full_history_distinguishes_transpositions_with_identical_fen(self):
        a = parse_pgn(TEXT.replace("1. e4", "1. Nf3 Nf6 2. Ng1 Ng8 3. e4"))
        b = parse_pgn(TEXT.replace("1. e4", "1. Nc3 Nc6 2. Nb1 Nb8 3. e4"))
        scores = {4: self.values[0], 5: self.values[1]}
        x, y = [targets(g, fingerprint(g), PROFILE.key, scores, [5])[0] for g in (a, b)]
        self.assertEqual(x.board.fen(), y.board.fen())
        self.assertEqual(len(x.board.move_stack), 4)
        self.assertTrue(x.board.is_repetition(2))
        self.assertNotEqual(x.source, y.source)
        self.assertNotEqual(x.board.move_stack, y.board.move_stack)
