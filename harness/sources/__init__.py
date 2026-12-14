"""Source adapters and shared browser-session helpers."""


class BrowserSessionLost(RuntimeError):
    """The Playwright browser, context, or page went away."""


def is_closed_error(exc):
    text = str(exc)
    return (
        type(exc).__name__ == "TargetClosedError"
        or "has been closed" in text
        or "Target closed" in text
        or "Connection closed" in text
        or "Browser has been closed" in text
    )


def require_open_page(source):
    """Raise BrowserSessionLost when the adapter's page is closed or gone."""
    page = getattr(source, "page", None)
    if page is None:
        raise BrowserSessionLost("no browser page")
    try:
        closed = page.is_closed()
    except Exception as exc:  # noqa: BLE001
        raise BrowserSessionLost(str(exc)) from exc
    if closed:
        raise BrowserSessionLost("page, context, or browser closed")
    return page
