import logging

from support_agent.logging_setup import PACKAGE_LOGGER, get_logger, setup_logging


def test_setup_sets_level() -> None:
    logger = setup_logging("debug")
    assert logger.level == logging.DEBUG


def test_setup_is_idempotent() -> None:
    setup_logging("INFO")
    logger = setup_logging("INFO")
    assert len(logger.handlers) == 1


def test_child_loggers_belong_to_package_logger() -> None:
    setup_logging("WARNING")
    child = get_logger(f"{PACKAGE_LOGGER}.tools.read_tools")
    assert child.getEffectiveLevel() == logging.WARNING
