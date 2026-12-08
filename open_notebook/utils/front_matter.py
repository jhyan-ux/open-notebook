"""Split a leading YAML front matter block off text before embedding.

Notes in this fork are Markdown. Many start with a block such as::

    ---
    title: Garden
    date: 2026-04-01
    publish: true
    summary: Tomatoes and rain
    ---

    Tomatoes need water.

That block is metadata. It stays in the stored note (and in a source's
stored ``full_text``) and is left out of the vector.

A block counts only when, after a BOM and leading whitespace, the first
line is ``---`` and a later line is exactly ``---`` or ``...``. Trailing
spaces or tabs on those lines are ignored. Anything else, including a
missing closer, is not a block: the original text is returned unchanged.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class FrontMatterSplit:
    """Body left after removing a leading YAML front matter block.

    ``found`` is False when ``original`` has no well-formed leading block.
    Then ``text`` is that same string and ``start`` is 0.

    When ``found`` is True, ``text`` is the body (it may be empty) and
    ``start`` is the code-point offset of that body in ``original``.
    ``end`` is ``start + len(text)``, so ``original[start:end] == text``.
    """

    text: str
    start: int
    found: bool

    @property
    def end(self) -> int:
        return self.start + len(self.text)


def _line_bounds(text: str, start: int) -> tuple[int, int]:
    """Return ``(content_end, next_start)`` for the line at ``start``.

    ``content_end`` excludes the line break. A CRLF pair is one break.
    """
    length = len(text)
    index = start
    while index < length and text[index] not in "\r\n":
        index += 1
    content_end = index
    if index >= length:
        return content_end, length
    if text[index] == "\r" and index + 1 < length and text[index + 1] == "\n":
        return content_end, index + 2
    return content_end, index + 1


def _fence(line: str) -> str:
    """Return ``---`` or ``...`` when ``line`` is that fence, else ``""``."""
    stripped = line.rstrip(" \t")
    if stripped in ("---", "..."):
        return stripped
    return ""


def split_leading_front_matter(text: str) -> FrontMatterSplit:
    """Return the body and where it starts inside ``text``.

    The stored string is not modified. Callers embed ``split.text`` and,
    when that body is empty, store no embedding.
    """
    if not text:
        return FrontMatterSplit(text=text, start=0, found=False)

    index = 0
    length = len(text)
    while index < length and (text[index] == "\ufeff" or text[index].isspace()):
        index += 1
    if index >= length:
        return FrontMatterSplit(text=text, start=0, found=False)

    content_end, next_start = _line_bounds(text, index)
    if _fence(text[index:content_end]) != "---":
        return FrontMatterSplit(text=text, start=0, found=False)

    cursor = next_start
    while cursor < length:
        content_end, next_start = _line_bounds(text, cursor)
        if _fence(text[cursor:content_end]) in ("---", "..."):
            return FrontMatterSplit(
                text=text[next_start:], start=next_start, found=True
            )
        if next_start == cursor:
            break
        cursor = next_start

    return FrontMatterSplit(text=text, start=0, found=False)
