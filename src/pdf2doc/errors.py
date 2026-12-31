class ConvertError(Exception):
    """A failure the user can act on; the message is shown without a traceback."""


def describe(exc: Exception, name: str) -> str:
    """One line for the user, the same in the terminal and on the page."""
    return str(exc) if isinstance(exc, ConvertError) else f"{name}: {exc!r}"
