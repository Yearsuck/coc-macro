"""Clan Games challenges: what a description asks for and which one to take first. Pure.

Only challenges that ordinary attacks complete are supported. Anything else (a given troop or spell, a time limit,
text that cannot be read) is None and is never accepted: the only way out of a wrong pick is throwing it away."""
import re
import unicodedata
from dataclasses import dataclass


@dataclass(frozen=True)
class Challenge:
    kind: str       # loot | structures | stars | building | percent
    village: str    # main | builder
    amount: int = 0


# what the OCR confuses in the game's font: t as b, y as g, i/l/j with each other (live: 'Desbruge ... consbrucbor',
# 'mulbjugador'). Text and keywords are folded alike, so either spelling matches.
_CONFUSED = str.maketrans("bylj", "tgii")


def _fold(text: str) -> str:
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    return re.sub("i+", "i", " ".join(plain.split()).translate(_CONFUSED))


def _number(text: str) -> int:
    found = re.search(r"\d[\d .]*", text)
    return int(re.sub(r"\D", "", found.group())) if found else 0


def parse(text: str) -> Challenge | None:
    t = _fold(text)

    def has(word: str) -> bool:
        return _fold(word) in t

    if has("constructor"):
        village = "builder"
    elif has("ugador"):                     # the OCR mangles the start: "mulbjugador", "mulbüugador"
        village = "main"
    else:
        return None
    if any(has(w) for w in ("usando", "primeros", "segundos", "con al menos", "sin usar")):
        return None
    if re.match(r"(reune|" + _fold("consigue") + "|" + _fold("gana") + r") \d+ " + _fold("estrella"), t):
        return Challenge("stars", village, _number(t))     # before loot: stars are 'gathered' too
    if re.match(r"reune \d", t):
        return Challenge("loot", village, _number(t))
    if re.search(r"% de " + _fold("destruccion"), t):     # in one multiplayer battle it rarely comes
        return Challenge("percent", village, _number(t)) if village == "builder" else None
    if re.match(_fold("destruye") + r" \d[\d .]* " + _fold("estructuras"), t):
        return Challenge("structures", village, _number(t))
    if t.startswith(_fold("destruye") + " "):
        return Challenge("building", village)
    return None


# easiest first: loot needs nothing but the usual farming; a percentage in one battle may never come with the
# automatic deployment, so it goes last
_ORDER = [("loot", "main"), ("loot", "builder"), ("structures", "main"), ("stars", "main"), ("building", "main"),
          ("structures", "builder"), ("building", "builder"), ("stars", "builder"),
          ("percent", "builder")]


def priority(challenge: Challenge) -> int:
    """Sort key: the smallest is taken first."""
    return _ORDER.index((challenge.kind, challenge.village))
