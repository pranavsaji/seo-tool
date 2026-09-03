import logging
import sys
from typing import Any

from rich.console import Console
from rich.logging import RichHandler

_console = Console(stderr=True)
_configured = False


def configure_logging(level: str = "INFO") -> None:
    global _configured
    if _configured:
        return

    logging.basicConfig(
        level=level,
        format="%(message)s",
        datefmt="[%X]",
        handlers=[
            RichHandler(
                console=_console,
                rich_tracebacks=True,
                tracebacks_show_locals=False,
                show_path=False,
            )
        ],
    )
    # Silence noisy third-party loggers
    for noisy in ("httpx", "httpcore", "playwright", "asyncio", "sqlalchemy.engine"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    _configured = True


def get_logger(name: str) -> logging.Logger:
    configure_logging()
    return logging.getLogger(name)


class BoundLogger:
    """Logger with persistent context fields — attach once, carried in every message."""

    def __init__(self, name: str, **context: Any) -> None:
        self._logger = get_logger(name)
        self._context = context

    def _fmt(self, msg: str, **kw: Any) -> str:
        """Format message with bound context + per-call kwargs merged."""
        combined = {**self._context, **kw}
        if not combined:
            return msg
        ctx = " ".join(f"{k}={v}" for k, v in combined.items())
        return f"{msg} | {ctx}"

    def bind(self, **extra: Any) -> "BoundLogger":
        return BoundLogger(self._logger.name, **{**self._context, **extra})

    def debug(self, msg: str, **kw: Any) -> None:
        self._logger.debug(self._fmt(msg, **kw))

    def info(self, msg: str, **kw: Any) -> None:
        self._logger.info(self._fmt(msg, **kw))

    def warning(self, msg: str, **kw: Any) -> None:
        self._logger.warning(self._fmt(msg, **kw))

    def error(self, msg: str, **kw: Any) -> None:
        self._logger.error(self._fmt(msg, **kw))

    def exception(self, msg: str, **kw: Any) -> None:
        self._logger.exception(self._fmt(msg, **kw))


def get_bound_logger(name: str, **context: Any) -> BoundLogger:
    return BoundLogger(name, **context)
