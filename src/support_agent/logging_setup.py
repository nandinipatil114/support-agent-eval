"""Logging configuration for the support_agent package."""

import logging
import sys

from support_agent.config import get_settings

PACKAGE_LOGGER = "support_agent"
_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"


def setup_logging(level: str | None = None) -> logging.Logger:
    """Configure the package logger. Safe to call more than once.

    Only the ``support_agent`` logger is configured, so noisy third-party
    libraries keep their own defaults.
    """
    resolved = (level or get_settings().log_level).upper()
    logger = logging.getLogger(PACKAGE_LOGGER)
    logger.setLevel(resolved)
    logger.handlers.clear()

    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(logging.Formatter(_FORMAT))
    logger.addHandler(handler)
    logger.propagate = False
    return logger


def get_logger(name: str) -> logging.Logger:
    """Return a child logger, e.g. get_logger(__name__)."""
    return logging.getLogger(name)
