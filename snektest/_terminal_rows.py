"""Keep codepoint-indexed annotations with the terminal cells they describe."""

lazy from collections.abc import Iterator

lazy from rich.cells import split_graphemes


def _clusters(text: str, marks: str) -> Iterator[tuple[str, int, str]]:
    # Rich groups zero-width characters (including tabs) with their base.
    # Handle tabs separately so they can advance to an actual tab stop.
    offset = column = 0
    for part in text.split("\t"):
        if offset:
            spaces = 8 - column % 8
            for _ in range(spaces):
                yield " ", 1, marks[offset - 1 : offset].strip()
            column += spaces
        spans, _ = split_graphemes(part)
        for start, end, size in spans:
            mark = marks[offset + start : offset + end].strip()[:1]
            yield part[start:end], size, mark
            column += size
        offset += len(part) + 1


def terminal_rows(text: str, marks: str, width: int) -> Iterator[tuple[str, str]]:
    """Fold a logical line, repeating each marker across its glyph's cells."""
    row: list[str] = []
    markers: list[str] = []
    used = 0
    for glyph, size, mark in _clusters(text, marks):
        if used and used + size > width:
            yield "".join(row), "".join(markers).rstrip()
            row.clear()
            markers.clear()
            used = 0
        row.append(glyph)
        markers.append((mark or " ") * size)
        used += size
    yield "".join(row), "".join(markers).rstrip()
