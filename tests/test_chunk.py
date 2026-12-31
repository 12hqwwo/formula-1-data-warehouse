from pathlib import Path

from f1_agent.rag.chunk import Chunk, split_markdown

KNOWLEDGE = Path(__file__).resolve().parents[1] / "docs" / "knowledge"


def test_split_keeps_heading():
    chunks = split_markdown("a.md", "# T\nintro\n## One\nx\n## Two\ny")
    assert [(c.heading, c.text) for c in chunks] == [("T", "intro"), ("One", "x"), ("Two", "y")]


def test_split_keeps_file_name():
    assert split_markdown("a.md", "## One\nx") == [Chunk("a.md", "One", "x")]


def test_split_drops_empty_sections():
    chunks = split_markdown("a.md", "# T\n\n## Empty\n\n## Full\n\ny\n")
    assert [(c.heading, c.text) for c in chunks] == [("Full", "y")]


def test_split_keeps_subheadings_inside_the_section():
    chunks = split_markdown("a.md", "## One\nx\n### Sub\nz")
    assert [(c.heading, c.text) for c in chunks] == [("One", "x\n### Sub\nz")]


def test_knowledge_documents_are_split_into_small_sections():
    names = ["data_coverage.md", "metrics.md", "schema.md", "scoring_rules.md"]
    assert sorted(path.name for path in KNOWLEDGE.glob("*.md")) == names
    for name in names:
        chunks = split_markdown(name, (KNOWLEDGE / name).read_text(encoding="utf-8"))
        assert len(chunks) > 1
        # The embedding model reads at most 512 tokens; longer text is cut off silently.
        assert max(len(chunk.heading.split() + chunk.text.split()) for chunk in chunks) <= 250
