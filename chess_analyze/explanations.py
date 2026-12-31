"""Short Russian comments supported by legal moves from the selected report."""

from dataclasses import dataclass

import chess

from .grading import CLASSIC, EDGE_CP, GATES, THRESHOLDS, Grade, expected, only_move

CLASSIC_EXPLANATIONS = "1.8-r1"
EXPLANATION_RULES = "1.10-r1"
NAMES = {chess.WHITE: "Белые", chess.BLACK: "Чёрные"}
GENITIVE = {chess.WHITE: "белых", chess.BLACK: "чёрных"}
PIECES = ("", "пешку", "коня", "слона", "ладью", "ферзя", "короля")
SUBJECTS = ("", "пешка", "конь", "слон", "ладья", "ферзь", "король")
VALUES = (0, 1, 3, 3, 5, 9, 0)
HORIZON = 6
# A display hint only. The classification still uses the exact WDL difference.
NEAR_BOUNDARY = 0.25
MOTIFS = {
    "mate": "Матовая линия", "fork": "Вилка с шахом", "material": "Потеря материала",
    "capture": "Взятие", "attack": "Нападение", "checking": "Шах",
    "promotion": "Превращение", "draw": "Ничья на доске", "discovery": "Вскрытое нападение",
}


def number(value):
    return f"{value:.2f}".replace(".", ",")


def step_title(board, move):
    return f"{board.fullmove_number}{'.' if board.turn else '...'} {board.san(move)}"


def legal_line(board, evaluation):
    """Only show a verified prefix. No null moves, missing plies or invented suffix."""
    if not evaluation or not evaluation.pv or evaluation.terminal:
        return ()
    if evaluation.fen and evaluation.fen != board.fen():
        return ()
    pos = board.copy()
    result = []
    for token in evaluation.pv:
        if not isinstance(token, str) or pos.is_game_over():
            break
        try:
            move = pos.parse_uci(token)
        except ValueError:
            break
        if not move:
            break
        result.append(move)
        pos.push(move)
    return tuple(result)


@dataclass(frozen=True, slots=True)
class Tactic:
    kind: str
    piece: int
    square: int
    # Extra evidence for a fork, at the position after the first reply.
    knight: int | None = None
    king: int | None = None

    def marks(self):
        if self.kind == "fork":
            return [[self.knight, self.king], [self.knight, self.square]]
        return [[self.square, self.square]]


@dataclass(frozen=True, slots=True)
class Attack:
    """The squares belong to one position of one verified variation."""
    line: str
    attacker: int
    target: int
    vacated: int = -1
    step: int = 1


@dataclass(frozen=True, slots=True)
class Explanation:
    text: str
    reason: str
    alternative: str = ""
    reply: str = ""
    motif: str = ""
    tactic: Tactic | None = None
    attack: Attack | None = None

    def comment(self, drop=None):
        value = f" Потеря — {number(drop)} п.п." if drop is not None else ""
        extra = ""
        if self.alternative and self.alternative not in self.text:
            extra = f" Рекомендация до хода — {self.alternative}."
        return self.text + value + extra


def _balance(board, color):
    return sum(value * (len(board.pieces(piece, color)) - len(board.pieces(piece, not color)))
               for piece, value in enumerate(VALUES) if value)


def _uncompensated(start, played, responses, alternative, final):
    """A conservative filter for simple losses in this line, never a proof of inevitability."""
    us = start.turn
    # Check every legal reply even when the PV stops at a capture. Checks
    # and promotions may be intermediate tactics. A terminal draw is not a loss.
    if final.outcome() or final.is_check():
        return False
    if any(final.is_capture(m) or m.promotion or final.gives_check(m) for m in final.legal_moves):
        return False
    if not alternative or alternative[0] == played:
        return False
    baseline = _balance(start, us)
    pos = start.copy(stack=False)
    for move in alternative[:HORIZON + 1]:
        pos.push(move)
    balance = _balance(final, us)
    if balance >= min(baseline, _balance(pos, us)):
        return False
    # If material comes back in the recorded continuation, or the line
    # contains an unresolved combination, keep just the factual first reply.
    for move in responses:
        if final.is_capture(move) or move.promotion or (final.turn == us and final.gives_check(move)):
            return False
        final.push(move)
    return not final.outcome()


def tactic(board, played, responses, alternative):
    """Recognise only simple concrete events traceable to a square and a PV step."""
    if not responses or played.promotion or board.is_en_passant(played):
        return None
    pos = board.copy()
    pos.push(played)
    first = responses[0]
    if first.promotion or pos.is_en_passant(first):
        return None
    victim = pos.piece_type_at(first.to_square)
    knight = pos.piece_type_at(first.from_square) == chess.KNIGHT
    pos.push(first)
    if (knight and len(responses) >= 3 and first.to_square in pos.checkers()
            and len(pos.checkers()) == 1):
        king, target = pos.king(pos.turn), responses[2].to_square
        piece = pos.piece_type_at(target)
        if (piece not in (chess.ROOK, chess.QUEEN, chess.BISHOP, chess.KNIGHT)
                or pos.color_at(target) != pos.turn or target not in pos.attacks(first.to_square)
                or any(m.to_square == first.to_square for m in pos.legal_moves)):
            return None
        escape, take = responses[1:3]
        if (escape.from_square != king or pos.is_capture(escape) or pos.gives_check(escape)
                or take.from_square != first.to_square):
            return None
        pos.push(escape)
        pos.push(take)
        if _uncompensated(board, played, responses[3:HORIZON], alternative, pos):
            return Tactic("fork", piece, target, first.to_square, king)
    elif (victim and not (victim == chess.PAWN and played.to_square == first.to_square)
          and _uncompensated(board, played, responses[1:HORIZON], alternative, pos)):
        return Tactic("material", victim, first.to_square)
    return None


def _attack(board, move):
    """First new direct attack on a piece. Do not infer the result of the attack."""
    if board.is_capture(move) or move.promotion or board.is_castling(move):
        return ""
    old = board.attacks(move.from_square)
    pos = _played(board, move)
    if pos.is_check() or pos.is_pinned(board.turn, move.to_square):
        return ""
    targets = pos.attacks(move.to_square) - old
    for piece in (chess.QUEEN, chess.ROOK, chess.BISHOP, chess.KNIGHT):
        for square in pos.pieces(piece, pos.turn):
            if square in targets:
                return f"{PIECES[piece]} на {chess.square_name(square)}"
    return ""


def _discovery(board, move):
    """A quiet reply vacates a ray from a stationary slider to an enemy piece."""
    if board.is_capture(move) or move.promotion or board.is_castling(move):
        return None
    pos = _played(board, move)
    if pos.is_check() or pos.is_game_over():
        return None
    found = None
    for source in board.attackers(board.turn, move.from_square):
        if board.piece_type_at(source) not in (chess.BISHOP, chess.ROOK, chess.QUEEN):
            continue
        for target in pos.attacks(source) - board.attacks(source):
            if pos.color_at(target) != pos.turn:
                continue
            if not chess.between(source, target) & chess.BB_SQUARES[move.from_square]:
                continue
            if found or target not in pos.pin(board.turn, source):
                return None
            found = Attack("reply", source, target, move.from_square)
    return found


def _alternative_attack(board, move):
    """Describe only the moved piece. Attacks in this line never count as replies."""
    if move.promotion or board.is_castling(move):
        return None
    pos = _played(board, move)
    source = move.to_square
    if pos.is_game_over():
        return None
    targets = [sq for sq in pos.attacks(source) - board.attacks(move.from_square)
               if pos.color_at(sq) == pos.turn and pos.piece_type_at(sq) in
               (chess.QUEEN, chess.ROOK, chess.BISHOP, chess.KNIGHT)]
    if len(targets) != 1 or targets[0] not in pos.pin(board.turn, source):
        return None
    if pos.piece_type_at(source) == chess.KING and pos.is_attacked_by(pos.turn, targets[0]):
        return None
    return Attack("best", source, targets[0])


def _describe_attack(attack, board, moves, title, played=""):
    pos = _played(board, moves[0])
    source, target = attack.attacker, attack.target
    piece = SUBJECTS[pos.piece_type_at(source)].capitalize()
    victim = pos.piece_type_at(target)
    if attack.line == "reply":
        text = f"Ход {title} освобождает поле {chess.square_name(attack.vacated)}."
    else:
        text = f"Вместо {played} можно было сыграть {title}."
    text += (f" {piece} с {chess.square_name(source)} атакует "
             f"{PIECES[victim]} на {chess.square_name(target)}.")
    if attack.line == "best":
        if (len(moves) > 1 and moves[1].from_square == target and not pos.is_capture(moves[1])
                and moves[1].to_square not in _played(pos, moves[1]).attacks(source)):
            text += f" В этом варианте {SUBJECTS[victim]} отходит ходом {step_title(pos, moves[1])}."
    elif (len(moves) >= 4 and moves[1].from_square != target
          and moves[2] == chess.Move(source, target) and moves[3].to_square == target
          and victim == pos.piece_type_at(source)):
        pos.push(moves[1])
        # A castling king can move a rook without starting on its square.
        if pos.is_capture(moves[2]):
            first = step_title(pos, moves[2])
            pos.push(moves[2])
            text += f" В этом варианте следует размен {first} {step_title(pos, moves[3])}."
    return text


def _describe_tactic(fact, opponent, title):
    square = chess.square_name(fact.square)
    piece = PIECES[fact.piece]
    if fact.kind == "fork":
        knight, king = chess.square_name(fact.knight), chess.square_name(fact.king)
        return (f"Вилка. После {title} конь с {knight} атакует короля на {king} и {piece} на {square}. "
                f"В этом варианте {opponent.lower()} забирают {piece}.")
    return (f"В варианте Stockfish {opponent.lower()} играют {title} и забирают {piece} на {square}. "
            "Сразу ответить взятием нельзя.")


def _mating_line(board, moves, count):
    """Quote only an actual mate and establish forced replies on their own boards."""
    pos = board.copy()
    names = []
    forced = False
    for index, move in enumerate(moves[:3]):
        if index == 1:
            forced = only_move(pos)
        names.append(step_title(pos, move))
        pos.push(move)
    who = NAMES[board.turn]
    if pos.is_checkmate() and len(names) == 1 and count == 1:
        return f"{who} ставят мат ходом {names[0]}."
    if pos.is_checkmate() and len(names) == 3 and count == 2:
        if forced:
            return (f"После {names[0]} единственный ответ — {names[1]}. "
                    f"{who} ставят мат ходом {names[2]}.")
        return f"Вариант мата в два хода — {' '.join(names)}."
    first = f" Первый ход — {names[0]}." if names else ""
    return f"Stockfish показывает мат за {GENITIVE[board.turn]} в {count} ход{_ending(count)}.{first}"


def _ending(n):
    if 11 <= n % 100 <= 14:
        return "ов"
    return {1: "", 2: "а", 3: "а", 4: "а"}.get(n % 10, "ов")


def explanation_version(rules):
    return CLASSIC_EXPLANATIONS if rules == CLASSIC else EXPLANATION_RULES


def _scale_reason(result):
    if result.key == "check":
        return "Изменения оценок противоречат друг другу или первому выбору движка."
    if result.key == "best":
        return "Ход совпал с первым выбором движка."
    if result.key == "edge":
        return "На краю шкалы ожидаемый результат почти не меняется. Категории качества нет."
    if result.reason == "limited":
        names = {"inaccuracy": "неточности", "mistake": "ошибки", "blunder": "зевка"}
        thresholds = [f"для {names[key]} — {floor} п."
                      for minimum, floor, key in reversed(GATES)
                      if result.drop > minimum and result.smooth < floor]
        return "Минимальное снижение " + ", ".join(thresholds)
    for minimum, floor, key in GATES:
        if result.key == key:
            return f"Для этой категории потеря больше {minimum} п.п., а снижение по шкале позиции не меньше {floor}."
    return ("Потеря не превышает 1 п.п." if result.key == "excellent"
            else "Потеря больше 1 п.п. и не превышает 3 п.п.")


def _reason(result, before, after, turn):
    if result.key == "pending":
        return "Дождитесь расчёта обеих позиций или продолжите разбор."
    if result.key == "missing":
        return {"position": "Позиции отчёта не совпадают с партией.",
                "line": "В отчёте нет допустимой рекомендации до хода."}.get(
                    result.reason, "В отчёте повреждена оценка.")
    a, b = expected(before, turn), expected(after, turn)
    side = "белых" if turn == "w" else "чёрных"
    change = f"Ожидаемый результат {side} по модели Stockfish — {number(a)}% → {number(b)}%."
    if result.key == "disputed":
        return "Ход исключён из статистики качества. Варианты и оценки каждого расчёта приведены ниже."
    if result.smooth is not None:
        if result.status in ("confirmed", "neutral"):
            change = f"Из одной позиции за {side} — лучший ход {number(a)}%, сыгранный {number(b)}%."
        if result.key == "best":
            difference = f"Разница между оценками {number(abs(result.signed))} п.п."
        elif result.signed < 0:
            difference = f"Рост на {number(-result.signed)} п.п."
        else:
            difference = f"Потеря {number(result.drop)} п.п."
        return (f"{change} {difference} Снижение по шкале позиции — {number(result.smooth)} п. "
                f"{_scale_reason(result)} Правила {result.rules}.")
    if result.key == "check":
        if result.reason == "saturated":
            detail = (f"У края шкалы оценка изменилась против {side} как минимум на {EDGE_CP} "
                      "сантипешек. Разница в процентах слишком мала для надёжной категории.")
        else:
            detail = "Прогноз до хода противоречит оценке после него или позиции на доске."
    elif result.key == "best":
        detail = "Первый ход варианта Stockfish. По правилам разбора потеря равна нулю."
    elif result.key == "forced":
        detail = "В исходной позиции возможен ровно один легальный ход."
    elif result.drop is None:
        detail = "Матовые линии оцениваются отдельно от шкалы численных потерь."
    else:
        start = 0
        for end, key in THRESHOLDS:
            if key == result.key:
                lower = f"Больше {start} и " if start else "От 0 "
                detail = f"{lower}до {end} п.п. включительно."
                break
            start = end
        else:
            detail = f"Больше {start} п.п."
    if result.drop is not None and result.key != "best":
        change += f" Потеря — {number(result.drop)} п.п."
        if result.key != "check":
            limit = next((bound for bound, _ in THRESHOLDS if abs(result.drop - bound) <= NEAR_BOUNDARY), None)
            if limit:
                detail += f" Потеря близка к границе {limit} п.п. При углублении метка может измениться."
    return f"{change} {detail} Правила {result.rules}."


def _special(result, board, current, move, before, after, best, reply):
    who, opponent = NAMES[board.turn], NAMES[not board.turn]
    if result.key == "disputed":
        return "При углублении категория изменилась или движок дал противоречивые оценки."
    if result.key == "edge":
        return ("Преимущество сохранилось, но запас уменьшился." if result.reason == "ahead"
                else "Перевес соперника вырос. Позиция уже была тяжёлой до хода.")
    if result.key == "check":
        if result.reason == "saturated":
            return "Оценка в пешках сильно снизилась, но ожидаемый результат почти не изменился."
        return "Оценки расходятся. Чтобы проверить этот ход, углубите разбор."
    if result.key == "forced":
        return ("Единственный легальный ответ на шах." if board.is_check() else
                "В этой позиции другого легального хода нет.")
    if result.key == "mate":
        return f"{who} ставят мат. У соперника нет ответа."
    if result.key == "allowed":
        prefix = ""
        if result.reason == "reversal":
            prefix = "Можно было поставить мат, а теперь матует соперник. "
        elif (piece := board.piece_type_at(move.to_square)) and not board.is_castling(move):
            prefix = f"{who} взяли {PIECES[piece]}. "
        return prefix + _mating_line(current, reply, abs(after.mate))
    if result.key == "missed":
        if best and _played(board, best[0]).is_checkmate():
            return f"Вместо этого можно было поставить мат ходом {step_title(board, best[0])}."
        return "До хода был путь к мату. " + _mating_line(board, best, abs(before.mate))
    if result.key in ("found", "kept"):
        count = abs(after.mate)
        return (f"{who} могут поставить мат в {count} ход{_ending(count)} "
                f"по оценке Stockfish. Сейчас ходят {opponent.lower()}.")
    if result.key == "mating":
        if result.reason == "remains":
            return "Угроза мата была и до хода. " + _mating_line(current, reply, abs(after.mate))
        return "После хода движок больше не показывает прежний мат соперника."
    return ""


def _draw(current):
    outcome = current.outcome()
    if not outcome or outcome.winner is not None:
        return ""
    return {
        chess.Termination.STALEMATE: "Пат. На доске ничья.",
        chess.Termination.INSUFFICIENT_MATERIAL: "Ничья. Мат невозможен из-за недостатка материала.",
        chess.Termination.SEVENTYFIVE_MOVES: "Ничья по правилу 75 ходов.",
        chess.Termination.FIVEFOLD_REPETITION: "Ничья из-за пятикратного повторения позиции.",
    }.get(outcome.termination, "На доске автоматическая ничья.")


def _played(board, move):
    pos = board.copy()
    pos.push(move)
    return pos


def explain(board: chess.Board, move: chess.Move, before, after, result: Grade,
            *, lines=None) -> Explanation:
    """Format the actual grade. Optional prevalidated PVs avoid replaying UI lines."""
    turn = "w" if board.turn else "b"
    reason = _reason(result, before, after, turn)
    if result.key in ("missing", "pending"):
        return Explanation(reason, reason)
    current = _played(board, move)
    best, reply = lines if lines is not None else (legal_line(board, before), legal_line(current, after))
    alternative = step_title(board, best[0]) if best and best[0] != move else ""
    response = step_title(current, reply[0]) if reply else ""
    opponent = NAMES[not board.turn]
    fact = None
    attack = None
    motif = ""
    if len(best) < len(before.pv) or len(reply) < len(after.pv):
        reason += " Недопустимая часть варианта скрыта."
    text = _special(result, board, current, move, before, after, best, reply)
    if result.key == "forced" and current.is_checkmate():
        text = "Единственный легальный ход ставит мат."
    if text and result.key not in ("check", "forced", "edge", "disputed"):
        motif = "mate"
    if after.terminal == "1/2-1/2" and (draw := _draw(current)):
        text = f"{draw} {text}".strip()
        motif = motif or "draw"
    if not text and result.key in ("inaccuracy", "mistake", "blunder"):
        fact = tactic(board, move, reply, best)
        if fact:
            text = _describe_tactic(fact, opponent, response)
            motif = fact.kind
        elif reply:
            target = reply[0].to_square
            piece = current.piece_type_at(target)
            if reply[0].promotion:
                text = f"{opponent} могут превратить пешку в {PIECES[reply[0].promotion]} ходом {response}."
                motif = "promotion"
            elif current.is_en_passant(reply[0]):
                text = f"{opponent} могут взять пешку на проходе ходом {response}."
                motif = "capture"
            elif piece and current.is_capture(reply[0]):
                text = f"{opponent} могут забрать {PIECES[piece]} на {chess.square_name(target)} ходом {response}."
                motif = "capture"
            elif current.gives_check(reply[0]):
                text = f"{opponent} могут дать шах ходом {response}."
                if len(reply) > 1 and only_move(pos := _played(current, reply[0])):
                    text += f" Единственный ответ — {step_title(pos, reply[1])}."
                motif = "checking"
            elif target_name := _attack(current, reply[0]):
                text = f"{opponent} могут сыграть {response} и атаковать {target_name}."
                motif = "attack"
            elif attack := _discovery(current, reply[0]):
                text = _describe_attack(attack, current, reply, response)
                motif = "discovery"
            else:
                text = f"{opponent} могут ответить ходом {response}."
        else:
            text = "В отчёте нет продолжения после хода."
        if not motif and alternative and (attack := _alternative_attack(board, best[0])):
            text = _describe_attack(attack, board, best, alternative, step_title(board, move))
    if not text:
        if result.key == "best":
            text = "Ход совпал с первым выбором Stockfish."
        elif result.drop == 0:
            text = "По оценке Stockfish ожидаемый результат не снизился."
        else:
            text = "Ход немного снижает ожидаемый результат."
        if response:
            text += f" {opponent} могут сыграть {response}."
    if result.smooth is not None and result.key in ("inaccuracy", "mistake", "blunder"):
        sign = 1 if board.turn else -1
        if not after.terminal and before.cp * sign > after.cp * sign > 0:
            text = (f"Преимущество {GENITIVE[board.turn]} уменьшилось с "
                    f"+{number(before.cp * sign / 100)} до +{number(after.cp * sign / 100)}. " + text)
    return Explanation(text, reason, alternative, response, motif, fact, attack)
