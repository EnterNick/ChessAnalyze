"""Cross-check the experimental scale against real reports and synthetic boundaries."""

import math
import unittest
from collections import Counter
from dataclasses import replace

import chess
import chess.pgn
from test_calibration import POSITIONS
from test_grading import DEMO, DEMO_EVALS

from chess_analyze.checks import assess
from chess_analyze.engine import Evaluation, loss, terminal_eval
from chess_analyze.explanations import explain
from chess_analyze.game import parse_pgn
from chess_analyze.grading import CLASSIC, LABELS, PROVISIONAL, RULES, UNRATED, grade, numeric, position_scale
from chess_analyze.records import Line, scored
from chess_analyze.review import Review


def evaluation(board, cp, percent, side, pv=()):
    """Use exact half-point counts. CP and WDL are both relative to the mover."""
    half = round(20 * percent)
    wins = max(0, half - 1000)
    defeats = max(0, 1000 - half)
    wdl = (wins, 1000 - wins - defeats, defeats)
    return Evaluation(board.fen(), wdl if side else wdl[::-1], cp if side else -cp,
                      pv=pv, depth=10, nodes=30_000)


def position(a=123, b=79, first=86.80, last=64.10, *, white=True, best=False):
    board = chess.Board()
    if not white:
        board.push_san("Nf3")
    move = board.parse_san("e4" if white else "e5")
    choice = move if best else board.parse_san("d4" if white else "d5")
    before = evaluation(board, a, first, white, (choice.uci(),))
    board.push(move)
    after = evaluation(board, b, last, white, ("e7e5" if white else "e2e4",))
    board.pop()
    return board, move, before, after


class ScaleTests(unittest.TestCase):
    def test_examples_are_symmetric_and_keep_the_original_loss(self):
        for a, b, start, end, score, key, status in (
            (123, 79, 86.8, 64.1, 3.91, "inaccuracy", "provisional"),
            (130, 84, 90.35, 65.75, 4.07, "inaccuracy", "provisional"),
            (161, 100, 96.45, 75.25, 5.30, "mistake", "provisional"),
            (168, 61, 99.3, 61, 9.40, "mistake", "provisional"),
            (629, 82, 100, 63.95, 33.53, "blunder", "base"),
            (802, -365, 100, 0, 74.35, "blunder", "base"),
            (-54, -157, 44.35, 0, 9.11, "mistake", "provisional"),
            (850, 361, 100, 100, 16.74, "edge", "base"),
            (1, -1, 50.05, 49.95, 0.18, "excellent", "base"),
            (107, 101, 82.4, 79.2, 0.53, "good", "base"),
        ):
            for white in (True, False):
                with self.subTest(a=a, b=b, white=white):
                    board, move, before, after = position(a, b, start, end, white=white)
                    old = grade(board, move, before, after, rules=CLASSIC)
                    result = grade(board, move, before, after)
                    self.assertEqual((result.key, result.status), (key, status))
                    self.assertAlmostEqual(result.smooth, score, places=2)
                    self.assertAlmostEqual(result.signed, start - end)
                    self.assertEqual(result.drop, loss(before, after, move.uci(), "w" if white else "b"))
                    if start - end > 20:
                        self.assertEqual(old.key, "blunder")
                    self.assertEqual(result.category in PROVISIONAL, status == "provisional")
                    self.assertEqual(result.badge()["rated"], result.category not in UNRATED)
                    self.assertEqual(board.fen(), before.fen)
                    self.assertEqual(len(board.move_stack), int(not white))

    def test_gates_exact_comparisons_no_presentation_rounding(self):
        for d, s, wanted in (
            (0, 0, "excellent"), (1, 2, "excellent"), (1.05, 2, "good"),
            (3, 3, "good"), (3.05, 0.99999, "good"), (3.05, 1, "inaccuracy"),
            (8, 10, "inaccuracy"), (8.05, 4.99999, "inaccuracy"), (8.05, 5, "mistake"),
            (20, 20, "mistake"), (20.05, 9.99999, "mistake"), (20.05, 10, "blunder"),
        ):
            self.assertEqual(numeric(d, s), wanted)
        for start, end, key in [(89.8, 69.8, "mistake"), (89.85, 69.8, "blunder")]:
            result = grade(*position(210, 0, start, end))
            self.assertEqual(result.key, key)
            self.assertEqual(result.drop, round(start - end, 2))

    def test_monotonic_gates_and_maximum_impact_of_one_pawn(self):
        levels = ["excellent", "good", "inaccuracy", "mistake", "blunder"]
        for drop in (0, 1, 1.05, 3, 3.05, 8, 8.05, 20, 20.05, 90):
            for smoothed in (0, 1, 2, 4.9999, 5, 9.99, 10, 25):
                rank = levels.index(numeric(drop, smoothed))
                self.assertLessEqual(rank, levels.index(numeric(drop + 0.05, smoothed)))
                self.assertLessEqual(rank, levels.index(numeric(drop, smoothed + 0.1)))
        self.assertAlmostEqual(position_scale(0), 50)
        for cp in range(-4000, 4001):
            self.assertLess(position_scale(cp) - position_scale(cp - 100), 10)
            self.assertLess(position_scale(cp) - position_scale(cp - 50), 5)
            self.assertAlmostEqual(position_scale(cp) + position_scale(-cp), 100)
        self.assertTrue(math.isfinite(position_scale(-(10**300))))

    def test_baseline_and_uncertainty_are_separate_from_severity(self):
        for drop, cp, status in [(14.95, 210, "base"), (15, 210, "provisional"),
                                 (30, 210, "provisional"), (30.05, 210, "base"),
                                 (70, 120, "provisional")]:
            result = grade(*position(cp, 0, 100, 100 - drop))
            self.assertEqual(result.status, status)
        self.assertEqual(grade(*position(210, 0, 80, 55)).category, "possible_blunder")
        self.assertEqual(grade(*position(210, 0, 80, 35)).category, "blunder")

    def test_extreme_expectations_and_sign_disagreements(self):
        cases = [
            ((400, 200, 99, 97), "edge", "ahead"),
            ((-177, -316, 0.7, 0), "edge", "behind"),
            ((1200, 1050, 100, 100), "edge", "ahead"),
            ((1200, 1051, 100, 100), "excellent", ""),
            ((300, 70, 75, 73), "check", "divergent"),
            ((100, 120, 75, 64), "check", "divergent"),
            ((120, 115, 75, 64), "check", "divergent"),
            ((20, 100, 50, 59), "check", "divergent"),
            ((180, 0, 50, 50.05), "check", "divergent"),
        ]
        for data, key, reason in cases:
            result = grade(*position(*data))
            self.assertEqual((result.key, result.reason), (key, reason))
            if key == "edge":
                info = explain(*position(*data), result)
                self.assertFalse(info.motif)
                self.assertNotIn("мат", info.text)
        self.assertEqual(grade(*position(0, 1, 50, 58)).key, "excellent")

    def test_pv_match_does_not_conceal_conflicting_evidence(self):
        for raw in (-8.05, -8, 0, 8, 8.05, 22.7):
            board, move, a, b = position(123, 79, 65, 65 - raw, best=True)
            result = grade(board, move, a, b)
            self.assertEqual(result.key, "check" if abs(raw) > 8 else "best")
            self.assertEqual(result.signed, raw)
            self.assertEqual(result.drop, max(0, raw))
            self.assertEqual(loss(a, b, move.uci(), "w"), 0)
            self.assertEqual(grade(board, move, a, b, rules=CLASSIC).key, "best")

    def test_reason_uses_actual_inputs_even_if_the_severity_was_limited(self):
        for white in (False, True):
            data = position(white=white)
            result = grade(*data)
            self.assertEqual(result.reason, "limited")
            info = explain(*data, result)
            for value in ("22,70", "3,91", RULES):
                self.assertIn(value, info.reason)
            self.assertNotIn("до 8 п.п.", info.reason)
            self.assertIn("для ошибки — 5 п., для зевка — 10 п.", info.reason)
            self.assertIn("белых" if white else "чёрных", info.text)
            self.assertIn("+0,79", info.text)

    def test_mate_and_draw_use_the_board_before_numeric_rules(self):
        board = chess.Board("k7/8/1QK5/8/8/8/8/8 w - - 0 1")
        move = board.parse_san("Qc7")
        a = evaluation(board, 350, 100, True, ("b6b7",))
        after = board.copy()
        after.push(move)
        b = terminal_eval(after)
        self.assertEqual(b.terminal, "1/2-1/2")
        result = grade(board, move, a, b)
        self.assertAlmostEqual(result.smooth, position_scale(350) - 50)
        self.assertEqual(result.key, "blunder")
        won = replace(a, cp=None, mate=1)
        self.assertEqual(grade(board, move, won, b).key, "missed")
        self.assertEqual(grade(board, move, a, replace(b, wdl=(0, 0, 1000))).key, "check")
        self.assertEqual(grade(board, move, a, replace(b, fen=a.fen)).key, "missing")
        self.assertEqual(assess(board, move, a, b, damaged=True).result.key, "missing")

    def test_demo_regrades_without_changing_original_metrics_or_variations(self):
        review = Review(parse_pgn(DEMO))
        review.set_report(DEMO_EVALS)
        review.select(8)
        updated = review.timeline()
        self.assertEqual(review.details["key"], "possible_blunder")
        scores = scored(Line.read(DEMO), 1, DEMO_EVALS).scores
        self.assertEqual([s.category for s in scores[6:9]],
                         ["possible_mistake", "possible_inaccuracy", "possible_blunder"])
        self.assertEqual(scores[8].drop, 44.85)
        review.set_report(DEMO_EVALS, rules=CLASSIC)
        self.assertEqual(review.details["key"], "blunder")
        self.assertEqual(updated["losses"], review.timeline()["losses"])
        self.assertEqual(updated["graph"], review.timeline()["graph"])

    def test_all_reference_positions_both_depths_and_frozen_counts(self):
        numeric_keys = {"excellent", "good", "inaccuracy", "mistake", "blunder"}
        transitions = Counter()
        changes = Counter()
        common = 0
        for row in POSITIONS:
            board = chess.Board(row["fen"])
            move = board.parse_uci(row["move"])
            after = board.copy()
            after.push(move)
            game = chess.pgn.Game(headers={"SetUp": "1", "FEN": row["fen"]})
            game.add_variation(move)
            review = Review(game)
            review.select(1)
            decisions = []
            for name in ("report", "deeper"):
                data = row[name]
                a = Evaluation.from_dict(dict(data["before"], fen=board.fen()))
                b = Evaluation.from_dict(dict(data["after"], fen=after.fen()))
                result = grade(board, move, a, b)
                decisions.append(result.key)
                review.set_report({0: a, 1: b})
                self.assertEqual(review.details["key"], result.category)
                self.assertEqual(review.details["title"], LABELS[result.category][0])
                self.assertEqual(review.timeline()["totals"][0]["key"], result.category)
                self.assertEqual(review.snapshot()["loss"], data["loss"] if data["loss"] is not None
                                 else loss(a, b, move.uci(), row["turn"]))
                if name == "report" and data["category"] == "blunder":
                    transitions[result.key] += 1
            old = [row[name]["category"] for name in ("report", "deeper")]
            if all(key in numeric_keys for key in old):
                common += 1
                for name, pair in [("classic", old), ("dual", decisions)]:
                    changes[name] += ("blunder" in pair and pair[0] != pair[1])
        self.assertEqual(common, 73)
        self.assertEqual(transitions, {"blunder": 20, "mistake": 1, "inaccuracy": 2})
        self.assertEqual(changes, {"classic": 6, "dual": 2})
