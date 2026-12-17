# ranks: texts that put things in an order by comparison alone, in the manner of
# lexorank (fractional indexing). the same format and the same answers as the ranks a
# page computes (@react-comp-misc/mui/rank.js), so a rank made here and a rank made
# by dragging on a page order one list.
#
# a rank is written with the digits 0-9 and the letters a-z and never ends with 0. two
# ranks compare character by character: "c" < "ci" < "d" < "d5" < "e". read as the
# digits of a fraction in base 36 after the point, every rank lies in (0, 1), and
# between any two ranks there is always another one.
#
#   rank_is_valid(rank)
#   rank_between(before="", after="")            a rank strictly between two; "" is an open end
#   rank_list_between(before, after, count)      count ranks between two, in order, spread evenly
#   rank_after(last="")                          a rank after the last one of a list: what a thing put at
#                                                the end is given. NOT the middle of what is left (which
#                                                would make ranks a character longer every few things): a
#                                                fixed step, so thousands of things put at the end keep
#                                                short ranks, with room between any two of them
#
# standalone: the standard library.

import re

RANK_DIGIT_TEXT = "0123456789abcdefghijklmnopqrstuvwxyz"
RANK_PATTERN = re.compile(r"^[0-9a-z]*[1-9a-z]$")
BASE = 36


class RankError(ValueError):
    pass


def rank_is_valid(rank):
    return isinstance(rank, str) and RANK_PATTERN.match(rank) is not None


def _range_check(rank_before, rank_after):
    for rank in (rank_before, rank_after):
        if rank != "" and not rank_is_valid(rank):
            raise RankError(f'"{rank}" is not a rank')
    if rank_before != "" and rank_after != "" and rank_before >= rank_after:
        raise RankError(f'"{rank_before}" does not come before "{rank_after}"')


def _midpoint(rank_a, rank_b):
    """the digits between a (possibly "") and b (None: the end of the range)."""
    if rank_b is not None:
        index_common = 0
        while index_common < len(rank_b) and (rank_a[index_common] if index_common < len(rank_a) else "0") == rank_b[index_common]:
            index_common += 1
        if index_common > 0:
            return rank_b[:index_common] + _midpoint(rank_a[index_common:], rank_b[index_common:])
    digit_a = 0 if rank_a == "" else RANK_DIGIT_TEXT.index(rank_a[0])
    digit_b = len(RANK_DIGIT_TEXT) if rank_b is None else RANK_DIGIT_TEXT.index(rank_b[0])
    if digit_b - digit_a > 1:
        # the middle, a half rounded up (as Math.round)
        return RANK_DIGIT_TEXT[(digit_a + digit_b + 1) // 2]
    if rank_b is not None and len(rank_b) > 1:
        return rank_b[:1]
    return RANK_DIGIT_TEXT[digit_a] + _midpoint(rank_a[1:], None)


def rank_between(rank_before="", rank_after=""):
    """a rank strictly between two: rank_before < result < rank_after. "" stands for an
    open end. raises RankError for what is no range."""
    _range_check(rank_before, rank_after)
    return _midpoint(rank_before, None if rank_after == "" else rank_after)


def _value_of(rank, width):
    value = 0
    for digit in rank.ljust(width, "0"):
        value = value * BASE + RANK_DIGIT_TEXT.index(digit)
    return value


def _of_value(value, width):
    digit_list = []
    for _ in range(width):
        value, rest = divmod(value, BASE)
        digit_list.append(RANK_DIGIT_TEXT[rest])
    return "".join(reversed(digit_list)).rstrip("0")


def rank_list_between(rank_before="", rank_after="", count=1):
    """count ranks between two, in order, spread evenly over the room between them."""
    _range_check(rank_before, rank_after)
    if count <= 0:
        return []
    if count == 1:
        return [rank_between(rank_before, rank_after)]
    need = count + 1
    width = max(1, len(rank_before), len(rank_after))
    while True:
        low = _value_of(rank_before, width)
        high = BASE ** width if rank_after == "" else _value_of(rank_after, width)
        if high - low >= need:
            step = (high - low) // need
            return [_of_value(low + step * (index + 1), width) for index in range(count)]
        width += 1


# a rank after the last one: a step of 36^4 at a width of 8 digits. from "i" on, that is some
# 800,000 things put at the end before the ranks grow longer, and 36^4 ranks of that width
# between any two neighbours
APPEND_WIDTH = 8
APPEND_STEP = BASE ** 4


def rank_after(rank_last=""):
    """a rank after rank_last ("" for a list with no rank yet)."""
    if rank_last == "":
        return rank_between("", "")
    if not rank_is_valid(rank_last):
        raise RankError(f'"{rank_last}" is not a rank')
    value = _value_of(rank_last[:APPEND_WIDTH], APPEND_WIDTH) + APPEND_STEP
    if value >= BASE ** APPEND_WIDTH:
        # the end of the range: the middle of what is left
        return rank_between(rank_last, "")
    return _of_value(value, APPEND_WIDTH)
