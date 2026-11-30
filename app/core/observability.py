
"""Safe structured logging helpers for EIDA."""
import json
import logging
import time
from functools import wraps
from typing import Callable, ParamSpec, TypeVar


P = ParamSpec("P")
R = TypeVar("R")


def elapsed_ms(started_at: float) -> float:
    return round((time.perf_counter() - started_at) * 1000, 2)


def log_event(
    logger: logging.Logger,
    level: int,
    event: str,
    **fields,
) -> None:
    safe_fields = {
        key: value
        for key, value in fields.items()
        if value is not None
    }

    logger.log(
        level,
        json.dumps(
            {"event": event, **safe_fields},
            default=str,
            sort_keys=True,
        ),
    )


def observe_operation(
    operation: str,
) -> Callable[[Callable[P, R]], Callable[P, R]]:
    """Log operation outcome and duration without logging arguments or results."""

    def decorator(function: Callable[P, R]) -> Callable[P, R]:

        @wraps(function)
        def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
            started_at = time.perf_counter()
            outcome = "success"

            try:
                return function(*args, **kwargs)

            except Exception:
                outcome = "failure"
                raise

            finally:
                log_event(
                    logging.getLogger(function.__module__),
                    (
                        logging.INFO
                        if outcome == "success"
                        else logging.ERROR
                    ),
                    "service_operation",
                    operation=operation,
                    outcome=outcome,
                    duration_ms=elapsed_ms(started_at),
                )

        return wrapper

    return decorator
