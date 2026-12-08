"""Leading YAML front matter is recognized only as a closed block."""

import pytest

from open_notebook.utils.front_matter import split_leading_front_matter

BODY = "Tomatoes need water.\n"
FIELDS = (
    "title: Garden\n"
    "date: 2026-04-01\n"
    "publish: true\n"
    "summary: Tomatoes and rain\n"
    "tag: garden\n"
    "cover: cover.jpg\n"
    "slug: garden-notes\n"
    "pinned: true\n"
    "graph: true\n"
)


def _closed(body: str = BODY, closer: str = "---", fields: str = FIELDS) -> str:
    return f"---\n{fields}{closer}\n{body}"


def test_text_without_front_matter_is_unchanged() -> None:
    text = "Just the note.\n"
    split = split_leading_front_matter(text)
    assert split.found is False
    assert split.text is text
    assert split.start == 0
    assert split.end == len(text)


def test_closed_block_leaves_the_body_and_its_offset() -> None:
    text = _closed()
    split = split_leading_front_matter(text)
    assert split.found is True
    assert split.text == BODY
    assert text[split.start : split.end] == BODY
    assert "publish:" not in split.text
    assert "summary:" not in split.text
    assert split.start == text.index(BODY)


def test_dots_close_the_block() -> None:
    text = _closed(closer="...")
    split = split_leading_front_matter(text)
    assert split.found is True
    assert split.text == BODY


def test_bom_and_leading_whitespace_are_tolerated() -> None:
    text = "\ufeff \n\t" + _closed()
    split = split_leading_front_matter(text)
    assert split.found is True
    assert split.text == BODY
    assert text[split.start : split.end] == BODY


def test_crlf_block_is_stripped() -> None:
    text = (
        "\ufeff\r\n---\r\n"
        "title: Garden\r\n"
        "publish: true\r\n"
        "summary: Tomatoes and rain\r\n"
        "---\r\n"
        "Tomatoes need water.\r\n"
    )
    split = split_leading_front_matter(text)
    assert split.found is True
    assert split.text == "Tomatoes need water.\r\n"
    assert text[split.start : split.end] == split.text
    assert "publish:" not in split.text


def test_trailing_spaces_on_the_fences_are_ignored() -> None:
    text = "---  \n" + FIELDS + "...\t\n" + BODY
    split = split_leading_front_matter(text)
    assert split.found is True
    assert split.text == BODY


@pytest.mark.parametrize(
    "text",
    [
        "---\ntitle: Garden\npublish: true\nno closer\n" + BODY,
        "Hello\n---\n" + FIELDS + "---\n" + BODY,
        "----\n" + FIELDS + "---\n" + BODY,
        "--- title: Garden ---\n" + BODY,
        "---\n" + FIELDS + "----\n" + BODY,
        "---\n\nJust a horizontal rule and then text.\n",
        "",
        "   \n\t",
        "---",
    ],
)
def test_malformed_or_absent_block_is_kept(text: str) -> None:
    split = split_leading_front_matter(text)
    assert split.found is False
    assert split.text is text
    assert split.start == 0


def test_empty_body_is_empty_at_the_end_of_the_block() -> None:
    text = "---\ntitle: only\npublish: false\n---\n"
    split = split_leading_front_matter(text)
    assert split.found is True
    assert split.text == ""
    assert split.start == len(text)
    assert split.end == len(text)


def test_whitespace_only_body_is_still_the_suffix() -> None:
    text = "---\ntitle: only\n---\n   \n"
    split = split_leading_front_matter(text)
    assert split.found is True
    assert split.text == "   \n"
    assert not split.text.strip()
    assert text[split.start : split.end] == split.text


def test_indented_closer_does_not_end_the_block() -> None:
    text = "---\n" + FIELDS + " ---\n" + BODY
    split = split_leading_front_matter(text)
    assert split.found is False
    assert split.text is text
