"""Build the bundled positional ECO dictionary from a local chess-openings checkout.

Input for ChessAnalyze 1.4 is https://github.com/lichess-org/chess-openings
revision 48a8c0e733facfdc9a3723fe882e51ec28014074 (CC0-1.0).
"""

import argparse
import csv
import re
from pathlib import Path

import chess


def build(path):
    names = {}
    for volume in "abcde":
        with (path / f"{volume}.tsv").open(encoding="utf-8") as file:
            for row in csv.DictReader(file, delimiter="\t"):
                board = chess.Board()
                for token in row["pgn"].split():
                    if not re.fullmatch(r"\d+\.", token):
                        board.push_san(token)
                names.setdefault(board.epd(), f'{row["eco"]}  {row["name"]}')
    target = Path(__file__).resolve().parents[1] / "chess_analyze/data/openings.tsv"
    target.write_text("".join(f"{key}\t{names[key]}\n" for key in sorted(names)), encoding="utf-8", newline="\n")
    print(f"{len(names)} позиций записано в {target}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    build(parser.parse_args().source)
