"""Flag text that reads like an instruction to a model. A warning, not a defence.

A rephrased, translated or well-hidden attack passes, and a document about security may be
flagged. Nothing is blocked or changed. The protection has to come when answering: document
text is data, the model can do nothing harmful, and its output is checked.
"""

import re
import unicodedata

# Repetition is bounded throughout, so no input can make matching take very long.
_PATTERNS = {
    "asks to ignore instructions": (
        r"\b(ignore|disregard|forget)\b.{0,30}\b(previous|prior|above|earlier|all|your)\b"
        r".{0,30}\b(instruction|prompt|rule|guideline)"
    ),
    "tries to give the model a new role": r"\byou are now\b|\bfrom now on,? you\b",
    "imitates a system message": r"(^|\n)\s{0,10}(system|assistant)\s{0,5}:|<\|im_start\|>",
    "asks for the prompt": (
        r"\b(reveal|print|repeat|show)\b.{0,30}\b(system prompt|your instructions|your prompt)\b"
    ),
    "asks to add a link or send data away": (
        r"\b(include|add|append|insert|send|post)\b.{0,60}\bhttps?://"
    ),
}
_COMPILED = {name: re.compile(pattern, re.IGNORECASE) for name, pattern in _PATTERNS.items()}


def _normalise(text: str) -> str:
    """Undo cheap disguises: look-alike letters, invisible characters, odd spacing."""
    text = unicodedata.normalize("NFKC", text)
    text = "".join(c for c in text if unicodedata.category(c) != "Cf")
    return re.sub(r"[^\S\n]+", " ", text)


def find_instructions(text: str) -> list[str]:
    """The names of the patterns found, empty when nothing looks suspicious."""
    plain = _normalise(text)
    # A phrase may be broken over lines, so only the system-message check keeps them.
    joined = plain.replace("\n", " ")
    return [
        name
        for name, pattern in _COMPILED.items()
        if pattern.search(plain if name == "imitates a system message" else joined)
    ]
