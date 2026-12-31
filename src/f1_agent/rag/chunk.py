"""Split a Markdown document into one chunk per "##" section."""

import re
from dataclasses import dataclass

# "#" (title) and "##" (section) start a new chunk; "###" stays inside its section.
HEADING = re.compile(r"^#{1,2} +(.+)$", re.MULTILINE)


@dataclass
class Chunk:
    file: str
    heading: str
    text: str


def split_markdown(file: str, text: str) -> list[Chunk]:
    """Return the sections that have a body; text before the first heading is ignored."""
    # With one capture group, split gives [preamble, heading, body, heading, body, ...].
    parts = HEADING.split(text)
    return [
        Chunk(file, heading.strip(), body.strip())
        for heading, body in zip(parts[1::2], parts[2::2])
        if body.strip()
    ]
