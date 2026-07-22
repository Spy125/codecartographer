def used():
    return internal()


def internal():
    return 42


def orphan():
    """Nobody calls this — the analyzer should flag it."""
    return "dead"
