"""Find the wake word in a transcript and work out what was asked.

Whisper hears "Rocketizer" as many things ("rocket riser", "rocketiser", "Rocket Tizer",
"rocket eyes her"...). We match the first few words fuzzily against the wake phrases
instead of needing an exact spelling.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Optional

DEFAULT_WAKE = ["rocketizer", "hey rocketizer", "ok rocketizer", "hey rocket", "रॉकेटाइज़र", "रोकेटाइजर"]   # Devanagari: multilingual models writing Hindi


@dataclass
class Command:
    intent: str          # ask | remember | start_recording | stop_recording | summarize | cancel | repeat | wake_only
    text: str            # the part after the wake word (cleaned)
    title: str = ""      # recording title, if given
    heard: str = ""      # full transcript


def _norm(s: str) -> list[str]:
    # keep letters of any script (Devanagari included) and their combining marks
    return re.sub(r"[^\w\u0900-\u097F' ]+", " ", s.lower()).split()


def _sim(a: str, b: str) -> float:
    return SequenceMatcher(None, a, b).ratio()


FILLERS = {"so", "okay", "ok", "hey", "hi", "um", "uh", "and", "yo", "hello", "the"}


_WORD = re.compile(r"[\w\u0900-\u097F']+")


def _skeleton(s: str) -> str:
    """Rough consonant sound of a word: 'Rachitizer', 'rocket tyres' and 'rocketizer' all come out as r-k-t-(s)-r."""
    s = s.lower()
    for a, b in (("ph", "f"), ("ck", "k"), ("ch", "k"), ("q", "k"), ("c", "k"), ("x", "ks"), ("z", "s"), ("d", "t")):
        s = s.replace(a, b)
    s = re.sub(r"[aeiouyhw'\s]", "", s)
    return re.sub(r"(.)\1+", r"\1", s)


def _score(cand: str, core: str) -> float:
    """Similarity of a heard word-run to the wake name: spelling, or failing that, consonant sound."""
    sc = _sim(cand, core)
    if sc >= 0.78 or not re.fullmatch(r"[a-z]+", core):
        return sc
    sk, kc = _skeleton(cand), _skeleton(core)
    # same first sound, similar consonant skeleton, and still somewhat similar spelling
    if sk[:1] == kc[:1] and len(kc) >= 4 and _sim(sk, kc) >= 0.85 and sc >= 0.6 and abs(len(cand) - len(core)) <= 3:
        return 0.78
    return sc


# words that never belong to a misheard wake word ("rockets ARE", "rock IT is")
_GLUE = {"are", "is", "it", "its", "the", "to", "of", "and", "a", "an", "in", "on", "for", "was", "were", "be", "so", "that",
         "this", "i", "we", "you", "at", "with", "as", "by", "from", "or", "not", "will"}
# how a command usually starts, used to accept a fuzzy wake match that has no pause after it
_CMD_START = {"how", "what", "what's", "whats", "which", "why", "when", "where", "who", "show", "start", "starts", "stop", "record",
              "recording", "remember", "note", "notes", "summarise", "summarize", "compare", "repeat", "cancel", "can", "could",
              "give", "tell", "list", "send", "did", "do", "does", "find", "check", "get", "please", "open", "create", "set",
              "yaad", "kitne", "kya", "batao"}


def find_wake(text: str, wake: list[str] | None = None, threshold: float = 0.78) -> Optional[str]:
    """Return the text after the wake phrase if the utterance starts with one, else None.

    Leading filler words ("so", "hey", "okay", "the") are skipped. The wake *name* ("rocketizer") is
    matched fuzzily, by spelling or by consonant sound. A short name ("hey rocket") must be near-exact
    and follow "hey"/"ok", so ordinary sentences that start with "the rocket ..." do not trigger it.
    """
    wake = wake or DEFAULT_WAKE
    spans = list(_WORD.finditer(text))
    words = [m.group(0).lower() for m in spans]
    i = 0
    while i < len(words) and i < 2 and words[i] in FILLERS:
        i += 1
    lead = set(words[:i])
    best = (0.0, 0)
    for w in wake:
        parts = _norm(w)
        need = [p for p in parts if p in FILLERS]
        core = "".join(p for p in parts if p not in FILLERS)
        if not core or (need and not (lead & set(need))):
            continue
        short = len(core) < 8
        for n in (1, 2, 3):
            if i + n > len(words):
                break
            if n > 1 and any(x in _GLUE for x in words[i + 1:i + n]):
                break
            cand = "".join(words[i:i + n])
            sc = _sim(cand, core) if short else _score(cand, core)
            if short and sc < 0.92:
                continue
            if sc > best[0] + 1e-9:
                best = (sc, i + n)
    if best[0] < threshold:
        return None
    end = spans[best[1] - 1].end()
    rest = text[end:]
    if best[0] < 0.9:
        # a fuzzy match must look like an address: a pause right after it, the end of the
        # utterance, or a command word next ("Rocky Ties, what is ..." yes; "Rocky tries to fix ..." no)
        nxt = [w for w in words[best[1]:best[1] + 2] if w not in ("and", "so", "um", "uh")]
        paused = re.match(r"^\s*[,.:;!?\-]", rest) is not None or not rest.strip()
        if not (paused or (nxt and nxt[0] in _CMD_START)):
            return None
    return rest.lstrip(" ,.:;!-?").strip()


_START = re.compile(r"^(please )?(start|starts|started|begin|begins) (a |the |to )?(recording|notes|note taking|taking notes)( (of|for|called|titled|named) (?P<t>.+))?$"
                    r"|^(the )?(recording|record) (start|starts|shuru|shuru karo|chalu|chalu karo|on)( (of|for|called|titled|named|about) (?P<t3>.+))?$"
                    r"|^(record|records|recording) \w+ (\w+ )?(meeting|call|conversation|moving|leading)( (called|titled|named|about) (?P<t4>.+))?$"
                    r"|^(please )?(record|take notes (on|of|for)) (this|the) (meeting|call|conversation)( (called|titled|named|about) (?P<t2>.+))?$")
_STOP = re.compile(r"^(please )?(stop|stops|stopped|top|end|ends|finish|pause) (the )?(recording|reporting|record|notes|note taking|taking notes)$"
                   r"|^(the )?(recording|record) (stop|band|band karo|khatam|khatam karo|off|end)$")
_REMEMBER = re.compile(r"^(please )?(remember|note( down)?|notes|noted|knows|save( a note)?|make a note|yaad rakhna|yaad rakho)( that| ki)?[ ,:]+(?P<x>.+)$")
_SUMMARY = re.compile(r"^(please )?(summari[sz](e|ed|es)|recap|sum up)( the| that| my| our)?( last)?( recording| meeting| call| conversation| notes)?$")
_CANCEL = re.compile(r"^(cancel|cancels|cancelled|canceled|never ?mind|forget it|stop)$")
_REPEAT = re.compile(r"^(repeat( \w+)?|say (that|it) again|what did you say)$")   # "repeat fat" = "repeat that"


def _title(low_title: str, original: str) -> str:
    """Recover the title with its original capitals from the un-lowered text."""
    low_title = low_title.strip()
    if not low_title:
        return ""
    i = original.lower().find(low_title)
    return (original[i:i + len(low_title)] if i >= 0 else low_title).strip(" .")


def parse(heard: str, wake: list[str] | None = None, require_wake: bool = True) -> Optional[Command]:
    rest = find_wake(heard, wake)
    if rest is None:
        if require_wake:
            return None
        rest = heard.strip()
    t = re.sub(r"\s+", " ", rest).strip()
    low = re.sub(r"\s+", " ", re.sub(r"[^a-z0-9' ,:]+", " ", t.lower())).strip(" ,")
    if not low:
        # nothing in Latin letters: either just the wake word, or a request in Devanagari
        return Command("ask", t, heard=heard) if re.search(r"\w", t) else Command("wake_only", "", heard=heard)
    low = low.replace(",", "").replace(":", "")
    if _STOP.match(low):
        return Command("stop_recording", t, heard=heard)
    m = _START.match(low)
    if m:
        return Command("start_recording", t, title=_title(m.group("t") or m.group("t2") or m.group("t3") or m.group("t4") or "", t), heard=heard)
    w = low.split()
    # Whisper sometimes mangles the verb ("dark recording ..."); "<one word> recording <title>" is still a start
    if len(w) >= 2 and w[1] in ("recording", "recordings") and w[0] not in ("the", "my", "that", "this", "last"):
        return Command("start_recording", t, title=_title(" ".join(w[2:]), t), heard=heard)
    if _SUMMARY.match(low):
        return Command("summarize", t, heard=heard)
    if _CANCEL.match(low) or (len(low.split()) == 1 and _sim(low, "cancel") >= 0.6):   # "Hansel", "Tancel"
        return Command("cancel", t, heard=heard)
    if _REPEAT.match(low):
        return Command("repeat", t, heard=heard)
    m = _REMEMBER.match(low)
    if m:
        # keep original casing for the remembered text
        x = m.group("x")
        i = t.lower().find(x[:12]) if x else -1
        return Command("remember", t[i:].strip() if i >= 0 else x, heard=heard)
    return Command("ask", t.rstrip(), heard=heard)
