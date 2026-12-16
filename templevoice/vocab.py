"""Fix the words Whisper reliably gets wrong in logistics talk.

Courier names and Indian places are rare in Whisper's training data, so it writes
"Del Haveri" for Delhivery, "Expressbee's" for Xpressbees, "pink codes" for pincodes.
faster-whisper also gets these words as a prompt (stt.VOCAB), but a fix-up list is
reliable on every engine, and it is easy to grow: add lines under [corrections] in
config.toml ("what Whisper wrote" = "what you meant").
"""
from __future__ import annotations

import re

DEFAULT = {
    r"del+ ?h?a?ve?r(y|i|ee)|delta very|dell has very|del very|deli very": "Delhivery",
    r"x ?press ?bee'?s|express ?bee'?s|x ?press bees": "Xpressbees",
    r"e ?-?cart|eckhart|e kart|ekart": "Ekart",
    r"blue ?dart|blue dot|bluedot": "Bluedart",
    r"shadow ?fax": "Shadowfax",
    r"ship ?rocket": "Shiprocket",
    r"pink ?codes|pin codes": "pincodes",
    r"pink ?code\b|pin code\b": "pincode",
    r"putna|patnaa": "Patna",
    r"wait discrepanc": "weight discrepanc",
    r"career (manager|partner|partners|pickup|pick up|performance|rates?|charges)": r"courier \1",
    r"\bn ?d ?r\b": "NDR",
    r"\br ?t ?o\b": "RTO",
    r"\ba ?w ?b\b": "AWB",
    r"\bc ?o ?d\b(?! liver)": "COD",
    r"rocket ?(t|d)?i(z|s)er|rocket ?eye ?zer|rock it izer|rocky tiger|racket ?izer|rocket ?timer|rocket ?heimer|rocket either|rokitizer|roketizer": "Rocketizer",
}


class Corrector:
    def __init__(self, extra: dict | None = None):
        self.rules = [(re.compile(k, re.I), v) for k, v in {**DEFAULT, **(extra or {})}.items()]

    def __call__(self, text: str) -> str:
        for rx, rep in self.rules:
            text = rx.sub(lambda m, rep=rep: m.expand(rep) if "\\" in rep else rep, text)
        return text
