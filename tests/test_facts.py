"""Recheck the frozen 1.8 controls without starting Stockfish or fetching games."""

import json
import unittest
from collections import Counter
from dataclasses import replace
from io import StringIO
from pathlib import Path

import chess
import chess.pgn

from chess_analyze.engine import Evaluation
from chess_analyze.explanations import EXPLANATION_RULES, Attack, explain, legal_line
from chess_analyze.export import annotated_pgn
from chess_analyze.grading import CLASSIC, ERRORS, RULES, grade
from chess_analyze.review import Review

DATA = Path(__file__).parent / "data"
ORIGINALS = json.loads((DATA / "grading-1.7.json").read_text(encoding="utf-8"))["positions"]
CONTROL = json.loads((DATA / "facts-1.8.json").read_text(encoding="utf-8"))
NEW_FACTS = {
    "S105": Attack("reply", chess.C1, chess.G5, chess.D2),
    "S127": Attack("best", chess.B4, chess.C3),
    "S143": Attack("reply", chess.D8, chess.H4, chess.G5),
    "S144": Attack("reply", chess.C8, chess.G4, chess.D7),
}


def report(board, move, row):
    pos = board.copy()
    pos.push(move)
    return (Evaluation.from_dict(dict(row["before"], fen=board.fen())),
            Evaluation.from_dict(dict(row["after"], fen=pos.fen())))


def original(case, profile="report"):
    row = next(r for r in ORIGINALS if r["case"] == case)
    board = chess.Board(row["fen"])
    move = board.parse_uci(row["move"])
    return board, move, *report(board, move, row[profile])


def describe(board, move, before, after):
    return explain(board, move, before, after, grade(board, move, before, after))


class FrozenFactsTests(unittest.TestCase):
    def test_control_games(self):
        seen = {chess.Board(row["fen"]).epd() for row in ORIGINALS}
        counts = Counter()
        games = CONTROL["positions"]
        self.assertEqual(len({r["game"] for r in games}), 40)
        self.assertEqual(sum(bool(r["previous"]) for r in games), 20)
        for row in games:
            with self.subTest(game=row["game"]):
                board = chess.Board()
                for token in row["moves"].split():
                    board.push_uci(token)
                self.assertEqual(row["result"], "1-0" if board.turn else "0-1")
                move = board.pop()
                self.assertNotIn(board.epd(), seen)
                seen.add(board.epd())
                before, after = report(board, move, row)
                result = grade(board, move, before, after, rules=CLASSIC)
                self.assertIn(result.key, ERRORS)
                self.assertEqual(result.key, row["grade"])
                info = explain(board, move, before, after, result)
                expected = NEW_FACTS.get(row["game"])
                self.assertEqual(info.attack, expected)
                discovery = expected and expected.line == "reply"
                self.assertEqual(info.motif, "discovery" if discovery else row["previous"])
                if info.motif == "mate":
                    counts["missed"] += 1
                    self.assertEqual(result.key, "missed")
                    for i, step in enumerate(legal_line(board, before)):
                        self.assertIn(board.san(step), info.text)
                        if i == 1:
                            self.assertEqual(board.legal_moves.count(), 1)
                        board.push(step)
                    self.assertTrue(board.is_checkmate())
                    continue
                if expected and expected.line == "best":
                    counts["best"] += 1
                    variation = legal_line(board, before)
                    self.assertNotEqual(move, variation[0])
                    self.assertEqual(variation[1].from_square, expected.target)
                    self.assertIn("Nd5", info.text)
                else:
                    counts["reply" if info.motif else "neutral"] += 1
                    board.push(move)
                    variation = legal_line(board, after)
                first = variation[0]
                self.assertIn(board.san(first), info.text)
                if info.motif in ("capture", "material"):
                    self.assertTrue(board.is_capture(first))
                    self.assertIn(chess.square_name(first.to_square), info.text)
                    if info.motif == "material":
                        board.push(first)
                        self.assertFalse(any(board.generate_legal_captures()))
                elif info.motif == "attack" or expected:
                    target = expected.target if expected else {"S010": chess.H8, "S026": chess.H6}[row["game"]]
                    source = expected.attacker if discovery else first.to_square
                    self.assertNotIn(target, board.attacks(source if discovery else first.from_square))
                    self.assertIn(chess.square_name(target), info.text)
                    if discovery:
                        self.assertEqual(expected.vacated, first.from_square)
                        self.assertIn(chess.square_name(first.from_square), info.text)
                        self.assertFalse(board.is_capture(first) or board.gives_check(first))
                    board.push(first)
                    self.assertEqual(board.color_at(source), not board.turn)
                    self.assertEqual(board.color_at(target), board.turn)
                    self.assertIn(target, board.attacks(source))
                    self.assertFalse(board.is_pinned(not board.turn, source))
                else:
                    self.assertIn("могут ответить ходом", info.text)
        self.assertEqual(counts, {"reply": 22, "missed": 1, "best": 1, "neutral": 16})

    def test_paired_positions_in_both_colours(self):
        # Matched controls use synthetic scores to isolate the geometry from WDL.
        pairs = CONTROL["pairs"]
        self.assertEqual(len({p["case"] for p in pairs}), 24)
        for row in pairs:
            with self.subTest(case=row["case"]):
                board = chess.Board(row["fen"])
                self.assertTrue(board.is_valid())
                move = board.parse_uci(row["move"])
                pos = board.copy()
                pos.push(move)
                before = Evaluation(board.fen(), (0, 1000, 0), cp=0, pv=tuple(row["best"]))
                wdl = (0, 0, 1000) if board.turn else (1000, 0, 0)
                after = Evaluation(pos.fen(), wdl, cp=-350 if board.turn else 350, pv=tuple(row["reply"]))
                self.assertEqual(len(legal_line(board, before)), len(before.pv))
                self.assertEqual(len(legal_line(pos, after)), len(after.pv))
                self.assertEqual(grade(board, move, before, after).key, "blunder")
                info = describe(board, move, before, after)
                self.assertEqual(info.attack.line if info.attack else "", row["fact"])
                self.assertEqual(info.motif, "discovery" if row["fact"] == "reply" else "")


class VariationTests(unittest.TestCase):
    def test_report_specific_exchange_and_retreat_in_pgn_and_review(self):
        for case, profile, phrase in (("C41", "report", "размен 6... Bxa3 7. Nxa3"),
                                      ("C41", "deeper", ""), ("C79", "report", "14... Ne8")):
            with self.subTest(case=case, profile=profile):
                board, move, before, after = original(case, profile)
                board.push(move)
                game = chess.pgn.Game.from_board(board)
                values = {0: before, 1: after}
                review = Review(game)
                review.set_report(values)
                review.select(1)
                text = review.details["text"]
                if phrase:
                    self.assertIn(phrase, text)
                else:
                    self.assertNotIn("размен", text)
                pgn = annotated_pgn(game, values, "Stockfish", with_comments=True)
                loaded = chess.pgn.read_game(StringIO(pgn))
                self.assertFalse(loaded.errors)
                self.assertIn(RULES, loaded.headers["Annotator"])
                self.assertIn(EXPLANATION_RULES, loaded.headers["Annotator"])
                self.assertIn(text, " ".join(loaded.end().comments))
                self.assertEqual(list(loaded.mainline_moves()), [move])
                self.assertEqual(annotated_pgn(loaded, values, "Stockfish", with_comments=True), pgn)
                self.assertFalse(game.end().comments)

    def test_no_invented_suffix_or_fallback_to_played_line(self):
        for case, term in (("C41", "размен"), ("C79", "отходит")):
            board, move, before, after = original(case)
            reply = case == "C41"
            ev = after if reply else before
            prefix = ev.pv[:3 if reply else 1]
            for pv in ((), ("0000",), prefix, (*prefix, "a9b3")):
                with self.subTest(case=case, pv=pv):
                    changed = replace(ev, pv=pv)
                    info = describe(board, move, before if reply else changed, changed if reply else after)
                    self.assertEqual(bool(info.attack), len(pv) >= len(prefix) and pv[0] != "0000")
                    self.assertNotIn(term, info.text)
            board.push(move)
            board.push_uci(after.pv[0])
            review = Review(chess.pgn.Game.from_board(board))
            review.select(1)
            review.set_report({0: before, 1: after})
            review.compare(1, reply)
            self.assertTrue(review.snapshot()["arrows"])
            review.set_report({0: before, 1: replace(after, pv=())} if reply else
                              {0: replace(before, pv=()), 1: after})
            self.assertFalse(review.details["factLine"])
            self.assertFalse(review.snapshot()["arrows"])

    def test_c78_target_can_still_advance(self):
        board, move, before, after = original("C78")
        info = describe(board, move, before, after)
        board.push(move)
        board.push_uci(after.pv[0])
        self.assertTrue(board.is_legal(chess.Move.from_uci("e4e3")))
        self.assertIn("атакует пешку на e4", info.text)
        self.assertNotIn("не может", info.text)
