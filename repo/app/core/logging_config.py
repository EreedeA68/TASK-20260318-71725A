"""Centralized logging configuration.

Configures structured logging across all application services with consistent
format, levels, and context fields (request ID, user ID, org ID).

Usage:
    Call ``setup_logging()`` once at application startup (e.g. in main.py lifespan).
"""

import logging
import sys


LOG_FORMAT = (
    "%(asctime)s | %(levelname)-8s | %(name)-25s | %(message)s"
)

DATE_FORMAT = "%Y-%m-%d %H:%M:%S"


def setup_logging(level: str = "INFO") -> None:
    """Configure the root logger and application loggers.

    Args:
        level: Logging level string (DEBUG, INFO, WARNING, ERROR).
    """
    root_logger = logging.getLogger()
    root_logger.setLevel(getattr(logging, level.upper(), logging.INFO))

    # Remove existing handlers to avoid duplicate output
    for handler in root_logger.handlers[:]:
        root_logger.removeHandler(handler)

    handler = logging.StreamHandler(sys.stdout)
    handler.setLevel(getattr(logging, level.upper(), logging.INFO))
    handler.setFormatter(logging.Formatter(LOG_FORMAT, datefmt=DATE_FORMAT))
    root_logger.addHandler(handler)

    # Set third-party loggers to WARNING to reduce noise
    for noisy_logger in ("uvicorn.access", "sqlalchemy.engine", "asyncio"):
        logging.getLogger(noisy_logger).setLevel(logging.WARNING)
