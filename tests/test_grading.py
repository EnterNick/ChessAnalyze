"""Saved engine evidence, the move scale and counterexamples for explanations."""

import json
import unittest
from dataclasses import replace
from io import StringIO
from pathlib import Path

import chess
import chess.pgn

from chess_analyze.engine import Evaluation, terminal_eval
from chess_analyze.explanations import EXPLANATION_RULES, explain, legal_line
from chess_analyze.export import annotated_pgn
from chess_analyze.game import fingerprint, parse_pgn
from chess_analyze.grading import CLASSIC, RULES, Grade, grade
from chess_analyze.records import Line, mate_change, scored
from chess_analyze.review import Review
from chess_analyze.study import Study

DATA = Path(__file__).resolve().parents[1] / "chess_analyze" / "data"
DEMO = (DATA / "demo.pgn").read_text(encoding="utf-8")
DEMO_EVALS = {i: Evaluation.from_dict(value) for i, value in
              enumerate(json.loads((DATA / "demo.json").read_text())["positions"])}
CATEGORIES = ["", "best", "best", "best", "inaccuracy", "inaccuracy", "blunder",
              "mistake", "blunder", "best", "allowed", "kept", "forced", "mate"]


def line(board, san):
    pos = board.copy()
    return tuple(pos.push_san(token).uci() for token in san.split())


def transition(board, played, better, reply):
    move = board.parse_san(played)
    before = Evaluation(board.fen(), (0, 1000, 0), cp=0, pv=line(board, better))
    pos = board.copy()
    pos.push(move)
    wdl = (0, 0, 1000) if board.turn else (1000, 0, 0)
    after = terminal_eval(pos) or Evaluation(pos.fen(), wdl, cp=-350 if board.turn else 350,
                                            pv=line(pos, reply))
    return move, before, after


def annotated(board, played, better, reply):
    move, before, after = transition(board, played, better, reply)
    result = grade(board, move, before, after)
    return explain(board, move, before, after, result)


class GradeTests(unittest.TestCase):
    def test_scale_from_either_colour_even_when_one_twentieth_over_boundary(self):
        for white in (True, False):
            b = chess.Board()
            if not white:
                b.push_san("e4")
            move, prev, after = transition(b, "a3" if white else "a6", "e4" if white else "e5", "")
            for half, label in ((0, "excellent"), (19, "excellent"), (20, "excellent"), (21, "good"),
                                (59, "good"), (60, "good"), (61, "inaccuracy"), (159, "inaccuracy"),
                                (160, "inaccuracy"), (161, "mistake"), (399, "mistake"),
                                (400, "mistake"), (401, "blunder")):
                wdl = (0, 1000-half, half)
                ev = replace(after, wdl=wdl if white else wdl[::-1])
                with self.subTest(white=white, drop=half/20):
                    result = grade(b, move, prev, ev, rules=CLASSIC)
                    self.assertEqual(result, Grade(label, drop=half/20, rules=CLASSIC))
                    self.assertEqual(b.fen(), prev.fen)
            # A zero loss alone does not establish a PV match.
            self.assertEqual(grade(b, move, replace(prev, pv=(move.uci(),)), after, rules=CLASSIC),
                             Grade("best", drop=0, rules=CLASSIC))

    def test_wdl_saturation_both_extremes_and_colours(self):
        for white in (True, False):
            for high in (True, False):
                b = chess.Board()
                if not white:
                    b.push_san("e4")
                sign = 1 if white else -1
                wdl = (1000, 0, 0) if white == high else (0, 0, 1000)
                move, prev, after = transition(b, "a3" if white else "a6", "e4" if white else "e5", "")
                prev = replace(prev, wdl=wdl, cp=(1200 if high else -400)*sign)
                after = replace(after, wdl=wdl, cp=prev.cp-150*sign)
                self.assertEqual(grade(b, move, prev, after, rules=CLASSIC),
                                 Grade("check", "saturated", 0, rules=CLASSIC))
                self.assertEqual(grade(b, move, prev, replace(after, cp=after.cp+sign), rules=CLASSIC).key,
                                 "excellent")

    def test_mate_transitions_and_legacy_metrics(self):
        b = chess.Board()
        move, prev, after = transition(b, "e4", "d4", "e5")
        won = replace(prev, cp=None, mate=3, wdl=(1000, 0, 0))
        losing = replace(prev, cp=None, mate=-2, wdl=(0, 0, 1000))
        win = replace(won, fen=after.fen, pv=("e7e5",), mate=4)
        lost = replace(losing, fen=after.fen, pv=("e7e5",))
        self.assertEqual(grade(b, move, prev, lost).key, "allowed")
        self.assertEqual(grade(b, move, won, after).key, "missed")
        self.assertEqual(grade(b, move, won, lost), Grade("allowed", "reversal"))
        self.assertEqual(mate_change(won, lost, "w"), "Мат упущен")
        self.assertEqual(grade(b, move, prev, win).key, "found")
        self.assertEqual(grade(b, move, won, win).key, "kept")
        self.assertEqual(grade(b, move, losing, lost), Grade("mating", "remains"))
        self.assertEqual(grade(b, move, losing, after), Grade("mating", "disappeared"))
        self.assertEqual(grade(b, move, replace(prev, pv=(move.uci(),)), lost).key, "check")
        text = explain(b, move, prev, lost, grade(b, move, prev, lost)).text
        self.assertIn("за чёрных в 2 хода", text)
        self.assertNotIn("единственный", text)

    def test_no_claims_from_bad_or_partial_data(self):
        b = chess.Board()
        move, prev, after = transition(b, "e4", "d4", "e5")
        for bad in (replace(prev, wdl=(500, 501, -1)), replace(prev, wdl=(1, 0, 1)),
                    replace(prev, pv=()), replace(prev, pv=("a1a5",)), replace(prev, pv=("0000",)),
                    replace(prev, fen=after.fen), replace(prev, cp=None)):
            self.assertEqual(grade(b, move, bad, after).key, "missing")
        self.assertEqual(grade(b, move, prev, None).key, "pending")
        self.assertEqual(grade(b, move, prev, prev).reason, "position")
        self.assertEqual(grade(b, move, prev, replace(after, cp=None, terminal="1-0")).key, "check")
        self.assertEqual(legal_line(b, replace(prev, pv=("d2d4", "d2d5"))), (b.parse_san("d4"),))
        self.assertEqual(legal_line(b, after), ())

    def test_stalemate_in_winning_position_is_not_a_mate(self):
        b = chess.Board("k7/8/1QK5/8/8/8/8/8 w - - 0 1")
        move, prev, after = transition(b, "Qc7", "Qa6+", "")
        prev = replace(prev, cp=800, wdl=(1000, 0, 0))
        self.assertEqual(after.terminal, "1/2-1/2")
        result = grade(b, move, prev, after)
        self.assertEqual((result.key, result.drop, result.status), ("blunder", 50, "base"))
        self.assertGreater(result.smooth, 40)
        self.assertIn("Пат", explain(b, move, prev, after, result).text)
        win = replace(prev, cp=None, mate=1, pv=("b6b7",))
        result = grade(b, move, win, after)
        self.assertEqual(result.key, "missed")
        text = explain(b, move, win, after, result).text
        self.assertIn("Пат", text)
        self.assertIn("1. Qb7#", text)

    def test_draw_reasons_preserve_history_and_are_not_inferred_from_results(self):
        for fen, san, alt, cause in (
            ("r5k1/2K5/8/8/8/8/8/8 w - - 0 2", "Kb7", "Kd7", ""),
            ("1r4k1/2K5/8/8/8/8/8/8 w - - 0 2", "Kxb8", "Kd7", "недостатка материала"),
            ("r5k1/2K5/8/8/8/8/8/8 w - - 149 77", "Kd7", "Kb7", "75 ходов"),
        ):
            b = chess.Board(fen)
            info = annotated(b, san, alt, "")
            if cause:
                self.assertIn(cause, info.text)
            else:
                self.assertNotIn("Ничья", info.text)
        b = chess.Board()
        for uci in (["g1f3", "g8f6", "f3g1", "f6g8"] * 4)[:-1]:
            b.push_uci(uci)
        info = annotated(b, "Ng8", "d5", "")
        self.assertIn("пятикратного повторения", info.text)
        self.assertEqual(len(b.move_stack), 15)

    def test_invalid_data_types_and_mate_wdl_conflict(self):
        b = chess.Board()
        move, prev, after = transition(b, "e4", "d4", "e5")
        for ev in (replace(prev, depth=-1), replace(prev, nodes=False), replace(prev, cp="22"),
                   replace(prev, terminal=None), replace(prev, wdl=None), replace(prev, pv=(None,))):
            self.assertEqual(grade(b, move, ev, after).key, "missing")
        for data in (None, {}, {"wdl": "1000"}, {"wdl": [1000, 0, 0], "pv": "e2e4"}):
            with self.assertRaises(TypeError):
                Evaluation.from_dict(data)
        wrong = replace(prev, mate=3, cp=None, wdl=(0, 0, 1000))
        self.assertEqual(grade(b, move, wrong, after), Grade("check", "conflict"))

    def test_indexed_report_rejects_wrong_side_or_move_clocks(self):
        line = Line.read(DEMO)
        for ply in (0, 3, 13):
            ev = DEMO_EVALS[ply]
            for bad_fen in (ev.fen.rsplit(" ", 2)[0] + " 99 100", DEMO_EVALS[ply + 1 if ply < 13 else 0].fen):
                supplied = {**DEMO_EVALS, ply: replace(ev, fen=bad_fen)}
                self.assertFalse(scored(line, 4, supplied).report_id)

    def test_saved_game_and_grade_are_consistent(self):
        record = scored(Line.read(DEMO), 7, DEMO_EVALS, rules=CLASSIC)
        self.assertEqual([s.category for s in record.scores], CATEGORIES)
        self.assertAlmostEqual(record.scores[8].drop, 44.85)
        self.assertIsNone(record.scores[10].drop)
        self.assertEqual(record.scores[10].mate, "Мат допущен")
        self.assertEqual(record.scores[12].mate, "Другие матовые линии")
        b = chess.Board()
        for i, point in enumerate(record.line.points, 1):
            move = chess.Move.from_uci(point.uci)
            before, after = DEMO_EVALS[i-1], DEMO_EVALS[i]
            result = grade(b, move, before, after, rules=CLASSIC)
            info = explain(b, move, before, after, result)
            if i == 6:
                self.assertIn("атаковать слона на g4", info.text)
                self.assertIn("4. h3", info.text)
                self.assertNotIn("Nc3", info.text)
            if i == 8:
                self.assertEqual(info.motif, "capture")
                self.assertEqual((info.alternative, info.reply), ("4... Nc6", "5. Nxe5"))
                self.assertNotIn("Bxd1", info.text)
            if i == 10:
                self.assertIn("ферзя", info.text)
                self.assertIn("единственный ответ — 6... Ke7", info.text)
                self.assertIn("7. Nd5#", info.text)
                self.assertEqual(info.alternative, "5... dxe5")
                short = explain(b, move, before, replace(after, pv=after.pv[:1]), result)
                self.assertNotIn("Ke7", short.text)
                self.assertIn("в 2 хода", short.text)
            if i == 13:
                self.assertFalse(info.reply)
            self.assertEqual(b.fen(), before.fen)
            b.push(move)


class TacticTests(unittest.TestCase):
    def test_discovery_does_not_replace_checks_captures_or_promotions(self):
        examples = (
            ("6k1/8/6p1/8/8/4p3/3P4/K1B5 b - - 0 1", "g5", "Kh8", "dxe3", "material"),
            ("8/1p6/2k5/8/8/1N6/8/KR6 b - - 0 1", "b6", "Kd6", "Na5+", "checking"),
            ("7k/4p3/2p5/3P4/4B3/8/8/K7 b - - 0 1", "e5", "Kg8", "dxe6", "capture"),
            ("4r2k/3P4/2B5/8/8/8/8/7K b - - 0 1", "Kh7", "Kg8", "d8=Q", "promotion"),
        )
        for fen, played, better, reply, motif in examples:
            with self.subTest(reply=reply):
                info = annotated(chess.Board(fen), played, better, reply)
                self.assertEqual(info.motif, motif)
                self.assertIsNone(info.attack)

    def test_castling_moves_the_target_without_an_exchange(self):
        board = chess.Board("4k2r/1p6/8/8/8/7N/8/K6R b k - 0 1")
        info = annotated(board, "b6", "b5", "Ng5 O-O Rh8+ Kxh8")
        self.assertEqual(info.motif, "discovery")
        self.assertNotIn("размен", info.text)

    def test_alternative_does_not_claim_escape_along_same_ray(self):
        board = chess.Board("8/7k/8/8/8/8/1B3q2/K7 w - - 0 1")
        info = annotated(board, "Kb1", "Bd4 Qe3", "Kg8")
        self.assertEqual(info.attack.line, "best")
        self.assertNotIn("отходит", info.text)

    def test_king_cannot_take_a_defended_piece_in_the_alternative(self):
        board = chess.Board("8/7k/8/8/8/2n5/8/K4R2 w - - 0 1")
        self.assertEqual(annotated(board, "Rf2", "Kb2", "Kg8").attack.line, "best")
        board.set_piece_at(chess.C8, chess.Piece(chess.ROOK, chess.BLACK))
        self.assertIsNone(annotated(board, "Rf2", "Kb2", "Kg8").attack)

    def test_rook_and_recapture_even_if_line_ends(self):
        hanging = chess.Board("r5k1/8/8/2K5/8/8/8/1R6 w - - 0 1")
        info = annotated(hanging, "Rb8+", "Rb7", "Rxb8")
        self.assertEqual(info.motif, "material")
        self.assertIn("ладью на b8", info.text)
        self.assertEqual(info.tactic.marks(), [[chess.B8, chess.B8]])
        exchange = chess.Board("r5k1/2K5/8/8/8/8/8/1R6 w - - 0 1")
        for response in ("Rxb8", "Rxb8 Kxb8"):
            info = annotated(exchange, "Rb8+", "Rb7", response)
            self.assertEqual(info.motif, "capture")
            self.assertIsNone(info.tactic)
            self.assertNotIn("нельзя", info.text)

    def test_knight_fork_and_truncated_pv(self):
        b = chess.Board("r3k3/7p/8/1N6/8/8/8/5K2 b - - 0 1")
        info = annotated(b, "h6", "Kd7 Nc7 Kxc7", "Nc7+ Kd7 Nxa8")
        self.assertEqual(info.motif, "fork")
        self.assertIn("конь с c7", info.text)
        self.assertIn("ладью на a8", info.text)
        self.assertEqual(info.tactic.marks(), [[chess.C7, chess.E8], [chess.C7, chess.A8]])
        for short in ("Nc7+", "Nc7+ Kd7", "Nc7+ Kd7 Nb5"):
            self.assertIsNone(annotated(b, "h6", "Kd7", short).tactic)

    def test_do_not_suggest_irreversible_losses_in_a_trade_or_special_capture(self):
        b = chess.Board()
        b.push_san("e4")
        b.push_san("d5")
        self.assertIsNone(annotated(b, "exd5", "Nc3", "Qxd5").tactic)
        ep = chess.Board("6k1/8/8/8/3p4/8/4P3/6K1 w - - 0 1")
        en_passant = annotated(ep, "e4", "e3", "dxe3")
        self.assertIsNone(en_passant.tactic)
        self.assertIn("на проходе", en_passant.text)
        promotion = chess.Board("6k1/8/8/8/8/8/1p5R/6K1 w - - 0 1")
        promoted = annotated(promotion, "Rh7", "Rb2", "b1=Q+")
        self.assertIsNone(promoted.tactic)
        self.assertIn("пешку в ферзя", promoted.text)
        self.assertEqual(promoted.motif, "promotion")

    def test_check_without_forced_evasion_and_unavoidable_exchange(self):
        board = chess.Board()
        board.push_san("e4")
        board.push_san("e5")
        info = annotated(board, "d3", "Nf3", "Bb4+ c3")
        self.assertEqual(info.motif, "checking")
        self.assertNotIn("Единственный", info.text)
        # An alternative capturing the same rook does not explain the error.
        b = chess.Board("r5k1/8/8/2K5/8/8/8/1R6 w - - 0 1")
        self.assertFalse(annotated(b, "Rb8+", "Ra1 Rxa1", "Rxb8").tactic)


class ExportTests(unittest.TestCase):
    def test_comment_export_is_repeatable_and_keeps_study_separate(self):
        original = DEMO.replace("1. e4 ", "1. e4 {[%clk 0:02:58]} ")
        game = parse_pgn(original)
        study = Study(Review(game))
        study.review.select(10)
        study.bookmark()
        study.arrow(chess.D1, chess.E1)
        study.start(True)
        study.play(chess.Move.from_uci("d6e5"))
        state = study.dump()
        classic = annotated_pgn(game, DEMO_EVALS, "Stockfish 16", study)
        text = annotated_pgn(game, DEMO_EVALS, "Stockfish 16", study, with_comments=True)
        self.assertIn("правила " + RULES, text)
        self.assertIn("пояснения " + EXPLANATION_RULES, text)
        self.assertNotIn(EXPLANATION_RULES, classic)
        self.assertNotIn("Зевок", classic)
        parsed = chess.pgn.read_game(StringIO(text))
        self.assertFalse(parsed.errors)
        nodes = list(parsed.mainline())
        self.assertEqual(len(nodes), 13)
        self.assertEqual(nodes[0].clock(), 178)
        self.assertIsNotNone(nodes[0].eval())
        comment = " ".join(nodes[9].comments)
        for word in ("Мат допущен", "ферзя", "dxe5", "Закладка"):
            self.assertIn(word, comment)
        self.assertEqual(len(nodes[9].arrows()), 1)
        old = annotated_pgn(game, DEMO_EVALS, "Stockfish 16", study, with_comments=True, rules=CLASSIC)
        self.assertEqual(old.count("Зевок"), 2)
        self.assertEqual(text.count("Возможный зевок"), 1)
        self.assertNotIn("Зевок.", text)
        self.assertEqual(len(nodes[8].variations), 2)
        self.assertFalse(nodes[8].variations[1].comments)
        reopened = parse_pgn(text)
        self.assertEqual(fingerprint(reopened), fingerprint(game))
        self.assertEqual(reopened.headers["Result"], game.headers["Result"])
        self.assertEqual(annotated_pgn(reopened, DEMO_EVALS, "Stockfish 16",
                                       study, with_comments=True), text)
        self.assertEqual(annotated_pgn(game, DEMO_EVALS, "Stockfish 16", study), classic)
        self.assertEqual(study.dump(), state)

    def test_only_complete_reports_and_legal_variations(self):
        game = parse_pgn(DEMO)
        partial = DEMO_EVALS.copy()
        del partial[4]
        with self.assertRaisesRegex(ValueError, "Завершите"):
            annotated_pgn(game, partial, "", with_comments=True)
        broken = DEMO_EVALS.copy()
        broken[5] = replace(broken[5], pv=("g7g1",))
        exported = annotated_pgn(game, broken, "", with_comments=True)
        self.assertIn("Нет оценки", exported)
        self.assertEqual(fingerprint(parse_pgn(exported)), fingerprint(game))
