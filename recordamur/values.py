"""
Tell a changed value from a different fact.

"The API rate limit is 100 requests" and "The API rate limit is 250 requests"
are one fact whose value changed.  "Room 101 has a projector" and "Room 102
has a projector" are two facts.  Both pairs differ by one number, so word
overlap cannot separate them; where the number stands in the sentence can.
"""

from __future__ import annotations

import re

_MONTH = (r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?"
          r"|Sept?(?:ember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\b\.?")
_DATE = (rf"{_MONTH}(?:\s+\d{{1,2}}(?:st|nd|rd|th)?\b(?!:))?(?:,?\s+\d{{4}}\b)?"
         rf"|\d{{1,2}}(?:st|nd|rd|th)?\s+{_MONTH}(?:\s+\d{{4}}\b)?"
         r"|\d{4}-\d{2}-\d{2}\b"
         r"|\d{1,2}/\d{1,2}(?:/\d{2,4})?\b"
         r"|Q[1-4]\b(?:\s+\d{4}\b)?"
         r"|(?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day\b")
_NUMBER = r"\d{1,2}:\d{2}(?:\s?[ap]m\b)?|[$€£]?v?\d[\d,]*(?:\.\d+)*(?:%|[A-Za-z]{1,3}\b)?"
_VALUE = re.compile(rf"(?<![\w.-])(?:(?P<date>{_DATE})|(?P<number>{_NUMBER}))(?![\w-])")

_FILLER = {"a", "an", "the", "now", "currently", "just"}
_DATE_VERBS = {"is", "are", "expires", "ends", "starts", "begins"}
_VERBS = _DATE_VERBS | {
    "has", "have", "costs", "cost", "takes", "uses", "equals", "allows", "lasts",
    "weighs", "earns", "pays", "needs", "supports", "runs", "requires", "keeps",
    "retains", "defaults", "listens", "polls", "retries", "gets",
}
# An event is something that happened and is never corrected by the next one,
# unless it is a plan: a deadline can move.
_PLANS = {"deadline", "due", "target", "launch", "release", "eta"}


def _values(text: str) -> list[str]:
    out = []
    for m in _VALUE.finditer(text):
        out.append(re.sub(r"[\s,.]+$|,", "", m.group().lower()))
    return out


def value_changed(a: str, b: str) -> bool:
    """The two texts hold different numbers, dates or amounts."""
    return sorted(_values(a)) != sorted(_values(b))


def _shape(text: str) -> tuple[list[str], int]:
    """Words with every value replaced by "\\0", and where the first one stands."""
    words = [
        w for w in re.findall(r"\0|[^\W_]+(?:['’-][^\W_]+)*", _VALUE.sub(" \0 ", text).lower())
        if w not in _FILLER
    ]
    return words, words.index("\0") if "\0" in words else -1


def corrects(new: str, old: str, event: bool = False) -> bool:
    """
    Is ``new`` the statement ``old`` with its value changed?

    Everything but one value must match, and that value must be the first one
    after a present-tense verb.  Before the verb it names the thing ("Room
    101 has…"); after another value it qualifies ("$500 for April").  When in
    doubt the answer is no: two facts kept side by side can still be
    corrected by hand, while a wrong yes hides a true fact.
    """
    shape, at = _shape(new)
    if not event:
        plain, other = " ".join(shape), " ".join(_shape(old)[0])
        if ("no longer " in plain) != ("no longer " in other) and _values(new) == _values(old):
            return plain.replace("no longer ", "") == other.replace("no longer ", "")
    if at < 0 or _shape(old)[0] != shape:
        return False
    # A value before the verb is part of the name ("The v3 launch is on…"), so look past it.
    verb = next((i for i, w in enumerate(shape) if w in _VERBS), len(shape))
    k = shape[:verb].count("\0")
    mine, theirs = list(_VALUE.finditer(new)), list(_VALUE.finditer(old))
    a, b = _values(new), _values(old)
    if len(a) != len(b) or k >= len(a) or a[k] == b[k] or a[:k] + a[k + 1:] != b[:k] + b[k + 1:]:
        return False
    stands = [i for i, w in enumerate(shape) if w == "\0"][k]
    dated = bool(mine[k].group("date") or theirs[k].group("date"))
    before = set(shape[:stands])
    if event and not before & _PLANS:
        return False
    return bool(before & (_DATE_VERBS if dated else _VERBS))
