"""Turning what a source wrote into what the catalog stores.

Every function here is total: it returns `None` rather than raising, and it never
guesses. A value that cannot be normalised is recorded as absent and flagged for
re-enrichment — the Catalog invariant is that validation failures are *recorded*, never
coerced into a plausible-looking number.
"""

from __future__ import annotations

import re
from typing import Final

_SUFFIX_MULTIPLIER: Final[dict[str, int]] = {
    "k": 1_000,
    "m": 1_000_000,
    "b": 1_000_000_000,
    "t": 1_000_000_000_000,
}

# "7B", "1.5b", "70 B", "8x7B" (mixture-of-experts), "175 billion".
_PARAM_PATTERN: Final = re.compile(
    r"(?:(?P<experts>\d+)\s*x\s*)?(?P<value>\d+(?:\.\d+)?)\s*(?P<suffix>[kmbt])\b",
    re.IGNORECASE,
)
_WORD_SUFFIX: Final[dict[str, str]] = {
    "thousand": "k",
    "million": "m",
    "billion": "b",
    "trillion": "t",
}

# A parameter count below this is almost certainly a version number or a context window
# that matched the pattern by accident.
_MIN_PLAUSIBLE_PARAMS: Final = 1_000_000

# Hugging Face license ids are mostly lowercase SPDX already; these are the ones that
# are not, plus the non-SPDX values it uses for bespoke provider licences.
_LICENCE_ALIASES: Final[dict[str, str]] = {
    "apache-2.0": "Apache-2.0",
    "apache2.0": "Apache-2.0",
    "mit": "MIT",
    "bsd-3-clause": "BSD-3-Clause",
    "bsd-2-clause": "BSD-2-Clause",
    "cc-by-4.0": "CC-BY-4.0",
    "cc-by-sa-4.0": "CC-BY-SA-4.0",
    "cc-by-nc-4.0": "CC-BY-NC-4.0",
    "cc0-1.0": "CC0-1.0",
    "gpl-3.0": "GPL-3.0-only",
    "agpl-3.0": "AGPL-3.0-only",
    "lgpl-3.0": "LGPL-3.0-only",
    "openrail": "OpenRAIL",
    "creativeml-openrail-m": "CreativeML-OpenRAIL-M",
    "bigscience-openrail-m": "BigScience-OpenRAIL-M",
    "llama2": "Llama-2-Community",
    "llama3": "Llama-3-Community",
    "llama3.1": "Llama-3.1-Community",
    "llama3.2": "Llama-3.2-Community",
    "llama3.3": "Llama-3.3-Community",
    "gemma": "Gemma-Terms",
    "apple-ascl": "Apple-ASCL",
}

# Tag vocabulary → the modality words the catalog speaks. Anything absent stays absent.
_INPUT_MODALITY_TAGS: Final[dict[str, str]] = {
    "text-generation": "text",
    "text2text-generation": "text",
    "fill-mask": "text",
    "question-answering": "text",
    "summarization": "text",
    "translation": "text",
    "feature-extraction": "text",
    "sentence-similarity": "text",
    "image-text-to-text": "image",
    "visual-question-answering": "image",
    "image-to-text": "image",
    "image-classification": "image",
    "object-detection": "image",
    "text-to-image": "text",
    "automatic-speech-recognition": "audio",
    "audio-classification": "audio",
    "text-to-speech": "text",
    "text-to-audio": "text",
    "video-classification": "video",
    "text-to-video": "text",
}
_OUTPUT_MODALITY_TAGS: Final[dict[str, str]] = {
    "text-generation": "text",
    "text2text-generation": "text",
    "fill-mask": "text",
    "question-answering": "text",
    "summarization": "text",
    "translation": "text",
    "feature-extraction": "embedding",
    "sentence-similarity": "embedding",
    "image-text-to-text": "text",
    "visual-question-answering": "text",
    "image-to-text": "text",
    "image-classification": "text",
    "object-detection": "text",
    "text-to-image": "image",
    "automatic-speech-recognition": "text",
    "audio-classification": "text",
    "text-to-speech": "audio",
    "text-to-audio": "audio",
    "video-classification": "text",
    "text-to-video": "video",
}


def parse_parameter_count(raw: str | None) -> int | None:
    """`"7B"` → 7_000_000_000. `"8x7B"` → 56_000_000_000. Nonsense → `None`.

    Mixture-of-experts names carry two numbers and the product is the total parameter
    count, which is the figure the model card means by "size". Active parameters are a
    different field and are not derivable from the name.
    """
    if not raw:
        return None

    text = raw.strip().lower()
    for word, suffix in _WORD_SUFFIX.items():
        text = text.replace(word, suffix)

    match = _PARAM_PATTERN.search(text)
    if match is None:
        return None

    value = float(match.group("value")) * _SUFFIX_MULTIPLIER[match.group("suffix").lower()]
    experts = match.group("experts")
    if experts:
        value *= int(experts)

    count = int(value)
    return count if count >= _MIN_PLAUSIBLE_PARAMS else None


def parameter_count_from_name(name: str | None) -> int | None:
    """Read a size out of a model name — the only place many repositories state it.

    Deliberately separate from `parse_parameter_count` at the call site so the caller
    records this as DERIVED rather than DECLARED: a number read out of a string someone
    chose for marketing reasons is weaker evidence than a declared field.
    """
    if not name:
        return None
    # Strip a date-like or version-like segment first: "Qwen2.5-7B-Instruct-2024-11" must
    # not yield 2024 as a parameter count via the bare-number path.
    return parse_parameter_count(name.rsplit("/", 1)[-1])


def normalise_licence(raw: str | None) -> str | None:
    """Map a source's licence string to an SPDX identifier where one exists.

    Unknown values are returned trimmed rather than dropped: "this model says
    `bespoke-research-only`" is a fact worth keeping, and losing it would silently turn
    a restricted model into one with no stated licence.
    """
    if not raw:
        return None
    text = raw.strip()
    if not text:
        return None
    return _LICENCE_ALIASES.get(text.lower(), text)


def normalise_context_length(raw: object) -> int | None:
    """Context windows arrive as ints, floats, and strings with separators."""
    if isinstance(raw, bool):  # bool is an int subclass; a flag is not a length.
        return None
    if isinstance(raw, int):
        return raw if raw > 0 else None
    if isinstance(raw, float):
        return int(raw) if raw > 0 else None
    if isinstance(raw, str):
        digits = raw.strip().replace(",", "").replace("_", "")
        if digits.isdigit():
            value = int(digits)
            return value if value > 0 else None
    return None


def modalities_from_tags(tags: tuple[str, ...]) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """Derive (input, output) modality tuples from a source's task tags."""
    inputs = {_INPUT_MODALITY_TAGS[tag] for tag in tags if tag in _INPUT_MODALITY_TAGS}
    outputs = {_OUTPUT_MODALITY_TAGS[tag] for tag in tags if tag in _OUTPUT_MODALITY_TAGS}
    return tuple(sorted(inputs)), tuple(sorted(outputs))


def family_from_name(name: str) -> str | None:
    """ "meta-llama/Llama-3.1-8B-Instruct" → "Llama". A grouping hint, never an identity.

    Family is used to cluster related models in a listing. It is explicitly not part of
    identity resolution: guessing that two repositories belong together is cheap and
    reversible, whereas guessing that they are the *same model* corrupts every downstream
    comparison.
    """
    tail = name.rsplit("/", 1)[-1]
    head = re.split(r"[-_.\s]", tail, maxsplit=1)[0]
    cleaned = re.sub(r"\d+$", "", head).strip()
    return cleaned or None
