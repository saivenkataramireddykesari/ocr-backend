import time
import logging
import functools
import traceback
from contextlib import contextmanager
import asyncio # Added import

logger = logging.getLogger(__name__)

def setup_logger_helper(logger_instance):
    global logger
    logger = logger_instance

class LoggableError(Exception):
    """Custom exception to carry additional logging context."""
    def __init__(self, message, failed_step=None, original_exception=None, duration=None):
        super().__init__(message)
        self.failed_step = failed_step
        self.original_exception = original_exception
        self.duration = duration


class StepLog:
    def __init__(self):
        self.duration = 0.0

@contextmanager
def log_step(step_name: str):
    step_log = StepLog()
    start_time = time.perf_counter()
    logger.info(f"STEP: {step_name} - Started")
    failed = False
    exc_info = None
    try:
        yield step_log
    except Exception as e:
        end_time = time.perf_counter()
        step_log.duration = end_time - start_time
        failed = True
        exc_info = e
        logger.error(f"STEP: {step_name} - FAILED after {step_log.duration:.2f} seconds")
        logger.error(f"  Exception: {e}")
        logger.error(f"  Traceback:\n{traceback.format_exc()}")
        raise LoggableError(
            f"Step '{step_name}' failed",
            failed_step=step_name,
            original_exception=e,
            duration=step_log.duration
        ) from e
    finally:
        if not failed:
            end_time = time.perf_counter()
            step_log.duration = end_time - start_time
            logger.info(f"STEP: {step_name} - Completed in {step_log.duration:.2f} seconds")


def time_and_log(func):
    """Decorator to log execution time and exceptions of a function."""
    @functools.wraps(func)
    async def async_wrapper(*args, **kwargs):
        start_time = time.perf_counter()
        step_name = f"Executing {func.__name__}"
        logger.info(f"STEP: {step_name} - Started")
        try:
            result = await func(*args, **kwargs)
            end_time = time.perf_counter()
            duration = end_time - start_time
            logger.info(f"STEP: {step_name} - Completed in {duration:.2f} seconds")
            return result
        except Exception as e:
            end_time = time.perf_counter()
            duration = end_time - start_time
            logger.error(f"STEP: {step_name} - FAILED after {duration:.2f} seconds")
            logger.error(f"  Exception: {e}")
            logger.error(f"  Traceback:\n{traceback.format_exc()}")
            raise LoggableError(
                f"Function '{func.__name__}' failed",
                failed_step=func.__name__,
                original_exception=e,
                duration=duration
            ) from e

    @functools.wraps(func)
    def sync_wrapper(*args, **kwargs):
        start_time = time.perf_counter()
        step_name = f"Executing {func.__name__}"
        logger.info(f"STEP: {step_name} - Started")
        try:
            result = func(*args, **kwargs)
            end_time = time.perf_counter()
            duration = end_time - start_time
            logger.info(f"STEP: {step_name} - Completed in {duration:.2f} seconds")
            return result
        except Exception as e:
            end_time = time.perf_counter()
            duration = end_time - start_time
            logger.error(f"STEP: {step_name} - FAILED after {duration:.2f} seconds")
            logger.error(f"  Exception: {e}")
            logger.error(f"  Traceback:\n{traceback.format_exc()}")
            raise LoggableError(
                f"Function '{func.__name__}' failed",
                failed_step=func.__name__,
                original_exception=e,
                duration=duration
            ) from e

    if asyncio.iscoroutinefunction(func):
        return async_wrapper
    else:
        return sync_wrapper
