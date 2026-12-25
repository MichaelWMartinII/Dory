"""Read a model's reply in the benchmark scripts."""


def response_text(resp) -> str:
    """The reply's text. Models that think put a block without text first."""
    return "".join(t for t in (getattr(b, "text", None) for b in resp.content) if isinstance(t, str))


def says_yes(text: str) -> bool:
    """A judge's verdict: a "yes" in its opening words, not in a later explanation."""
    return "yes" in text.strip().lower()[:40]
