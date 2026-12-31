"""Reproduce the 1.7 release sample offline, including both navigation roots."""

import json
import unittest
from collections import Counter
from pathlib import Path

import chess
import chess.pgn

from chess_analyze.engine import Evaluation
from chess_analyze.explanations import CLASSIC_EXPLANATIONS, Attack, explain, legal_line
from chess_analyze.grading import CLASSIC, ERRORS, grade
from chess_analyze.records import stage
from chess_analyze.review import Review

DATA = json.loads((Path(__file__).parent / "data" / "grading-1.7.json").read_text(encoding="utf-8"))
POSITIONS = DATA["positions"]

# Reviewed deltas from 1.7-r1. Keep the two original sets of labels and
# motifs intact. Only an attack in the reply changes the primary motif.
COMMON_1_8 = {
    "C20": Attack("reply", chess.E3, chess.C5, chess.D4),
    "C21": Attack("best", chess.E7, chess.D5),
    "C41": Attack("reply", chess.F8, chess.A3, chess.E7),
    "C44": Attack("best", chess.E6, chess.G5),
    "C78": Attack("reply", chess.G2, chess.E4, chess.F3),
    "C79": Attack("best", chess.E5, chess.F6),
}
CHANGES_1_8 = {
    "report": {**COMMON_1_8, "C12": Attack("reply", chess.C1, chess.G5, chess.D2)},
    "deeper": {**COMMON_1_8, "V08": Attack("best", chess.B5, chess.C6)},
}


class CalibrationTests(unittest.TestCase):
    def test_disjoint_games_positions_and_release_counts(self):
        self.assertEqual(DATA["rules"], CLASSIC)
        self.assertEqual(DATA["profile"]["build"], DATA["comparison"]["build"])
        self.assertEqual(DATA["profile"]["budget"]["nodes"], 30_000)
        self.assertEqual(DATA["comparison"]["budget"]["nodes"], 300_000)
        self.assertEqual(len({p["case"] for p in POSITIONS}), 120)
        self.assertEqual(len({p["fen"] for p in POSITIONS}), 120)
        groups = [{p["game"] for p in POSITIONS if p["case"].startswith(k)} for k in ("C", "V")]
        self.assertTrue(groups[0].isdisjoint(groups[1]))
        self.assertEqual(len(groups[0] | groups[1]), 114)
        for prefix, total, unchanged, errors, generic in (("C", 80, 64, 39, 12), ("V", 40, 25, 19, 4)):
            rows = [r for r in POSITIONS if r["case"].startswith(prefix)]
            self.assertEqual(len(rows), total)
            self.assertEqual({r["turn"] for r in rows}, {"w", "b"})
            self.assertEqual({r["source"] for r in rows}, {"chess", "lichess", "local"})
            self.assertEqual({r["stage"] for r in rows}, {"Дебют", "Миттельшпиль", "Эндшпиль"})
            self.assertEqual(sum(r["report"]["category"] == r["deeper"]["category"] for r in rows), unchanged)
            motifs = Counter(r["report"]["motif"] for r in rows if r["report"]["category"] in ERRORS)
            self.assertEqual(sum(motifs.values()), errors)
            self.assertEqual(motifs[""], generic)
            self.assertEqual(sum(r["sample"] == "threshold" for r in rows), 8)

    def test_frozen_labels_evidence_and_navigation_on_both_profiles(self):
        self.assertEqual(CLASSIC_EXPLANATIONS, "1.8-r1")
        counts = {"report": Counter(), "deeper": Counter()}
        for case in POSITIONS:
            board = chess.Board(case["fen"])
            self.assertTrue(board.is_valid())
            self.assertEqual(case["stage"], stage(board))
            self.assertEqual(case["turn"], "w" if board.turn else "b")
            played = board.parse_uci(case["move"])
            after = board.copy()
            after.push(played)
            game = chess.pgn.Game(headers={"SetUp": "1", "FEN": case["fen"]})
            game.add_variation(played)
            review = Review(game, rules=CLASSIC)
            review.select(1)
            for name in ("report", "deeper"):
                with self.subTest(case=case["case"], profile=name):
                    report = case[name]
                    a = Evaluation.from_dict(dict(report["before"], fen=board.fen()))
                    b = Evaluation.from_dict(dict(report["after"], fen=after.fen()))
                    res = grade(board, played, a, b, rules=CLASSIC)
                    self.assertEqual((res.key, res.reason, res.drop),
                                     (report["category"], report["reason"], report["loss"]))
                    info = explain(board, played, a, b, res)
                    change = CHANGES_1_8[name].get(case["case"])
                    if change:
                        self.assertEqual(report["motif"], "")
                    self.assertEqual(info.attack, change)
                    discovery = change and change.line == "reply"
                    self.assertEqual(info.motif, "discovery" if discovery else report["motif"])
                    if res.key in ERRORS:
                        counts[name]["main" if info.motif else "best" if change else "neutral"] += 1
                    review.set_report({0: a, 1: b})
                    self.assertEqual(review.details["key"], res.key)
                    self.assertEqual(review.details["text"], info.text)
                    self.assertEqual(review.details["explanationVersion"], CLASSIC_EXPLANATIONS)
                    if change:
                        self.assertEqual(review.details["factLine"], change.line)
                        self.assertEqual(review.details["factStep"], 1)
                        self.assertEqual(review.details["factFrom"], change.attacker)
                        self.assertEqual(review.details["factTo"], change.target)
                        self.assertEqual(review.details["factVacated"], change.vacated)
                    self.assertEqual(review.timeline()["totals"][0][case["turn"]], [1])
                    for reply, origin, score in ((False, board, a), (True, after, b)):
                        line = legal_line(origin, score)
                        if not line:
                            self.assertFalse(review.reply if reply else review.best)
                            continue
                        review.compare(0, reply)
                        self.assertEqual(review.snapshot()["fen"], origin.fen())
                        target = origin.copy()
                        for step, move in enumerate(line, start=1):
                            target.push(move)
                            review.step(1)
                            state = review.snapshot()
                            self.assertEqual(state["fen"], target.fen())
                            if change:
                                visible = reply == discovery and step == 1
                                arrow = {"path": [change.attacker, change.target],
                                         "kind": "threat" if reply else "engine"}
                                self.assertEqual(state["arrows"], [arrow] if visible else [])
                        review.compare(-1)
                        self.assertEqual(review.snapshot()["fen"], after.fen())
                        self.assertEqual(review.snapshot()["arrows"], [])
                    self.check_evidence(after, b, info)
                    self.assertEqual(board.fen(), case["fen"])
                    self.assertEqual(board.move_stack, [])
        self.assertEqual(counts["report"], {"main": 46, "best": 3, "neutral": 9})
        self.assertEqual(counts["deeper"], {"main": 46, "best": 4, "neutral": 8})

    def check_evidence(self, after, score, info):
        if info.motif not in {"fork", "capture", "material", "attack", "checking"}:
            return
        pos = after.copy()
        line = legal_line(pos, score)
        move = line[0]
        self.assertIn(pos.san(move), info.text)
        if info.motif in {"capture", "material"}:
            self.assertTrue(pos.is_capture(move))
        if info.motif == "checking":
            self.assertTrue(pos.gives_check(move))
        pos.push(move)
        if info.motif == "attack":
            targets = pos.attacks(move.to_square) - after.attacks(move.from_square)
            self.assertTrue(any(pos.color_at(sq) == pos.turn and chess.square_name(sq) in info.text
                                for sq in targets))
        if info.motif == "fork":
            self.assertEqual(pos.piece_type_at(move.to_square), chess.KNIGHT)
            self.assertIn(move.to_square, pos.checkers())
            self.assertIn(line[2].to_square, pos.attacks(move.to_square))
            self.assertFalse(any(m.to_square == move.to_square for m in pos.legal_moves))
            pos.push(line[1])
            self.assertTrue(pos.is_capture(line[2]))
            self.assertEqual(line[2].from_square, move.to_square)
            pos.push(line[2])
        if info.tactic:
            self.assertFalse(any(pos.is_capture(m) for m in pos.legal_moves))
            self.assertIn(chess.square_name(info.tactic.square), info.text)
