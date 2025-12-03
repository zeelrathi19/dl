"""
Production-Ready Logging Configuration
Provides structured logging with JSON support, request tracking, and performance metrics
"""

import logging
import sys
import json
import time
from pathlib import Path
from logging.handlers import RotatingFileHandler, TimedRotatingFileHandler
from typing import Optional, Dict, Any
from datetime import datetime
from functools import wraps


class StructuredFormatter(logging.Formatter):
    """
    Custom formatter that outputs structured logs with additional context
    """

    def format(self, record: logging.LogRecord) -> str:
        # Add timestamp
        record.timestamp = datetime.utcnow().isoformat()

        # Add request ID if available
        if not hasattr(record, 'request_id'):
            record.request_id = '-'

        # Add duration if available
        if not hasattr(record, 'duration_ms'):
            record.duration_ms = '-'

        return super().format(record)


class JSONFormatter(logging.Formatter):
    """
    Formatter that outputs logs as JSON for easy parsing and analysis
    """

    def format(self, record: logging.LogRecord) -> str:
        log_data = {
            'timestamp': datetime.utcnow().isoformat(),
            'level': record.levelname,
            'logger': record.name,
            'message': record.getMessage(),
            'module': record.module,
            'function': record.funcName,
            'line': record.lineno,
        }

        # Add request ID if available
        if hasattr(record, 'request_id'):
            log_data['request_id'] = record.request_id

        # Add duration if available
        if hasattr(record, 'duration_ms'):
            log_data['duration_ms'] = record.duration_ms

        # Add any extra fields
        if hasattr(record, 'extra'):
            log_data.update(record.extra)

        # Add exception info if present
        if record.exc_info:
            log_data['exception'] = self.formatException(record.exc_info)

        return json.dumps(log_data)


class PerformanceLogger:
    """
    Context manager and decorator for performance logging
    """

    def __init__(self, logger: logging.Logger, operation: str, request_id: Optional[str] = None):
        self.logger = logger
        self.operation = operation
        self.request_id = request_id or '-'
        self.start_time = None

    def __enter__(self):
        self.start_time = time.time()
        self.logger.info(
            f"[{self.request_id}] Starting: {self.operation}",
            extra={'request_id': self.request_id, 'operation': self.operation}
        )
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        duration_ms = (time.time() - self.start_time) * 1000
        if exc_type is None:
            self.logger.info(
                f"[{self.request_id}] Completed: {self.operation} ({duration_ms:.2f}ms)",
                extra={'request_id': self.request_id, 'operation': self.operation, 'duration_ms': duration_ms}
            )
        else:
            self.logger.error(
                f"[{self.request_id}] Failed: {self.operation} ({duration_ms:.2f}ms) - {exc_val}",
                extra={'request_id': self.request_id, 'operation': self.operation, 'duration_ms': duration_ms},
                exc_info=True
            )


def log_performance(operation_name: Optional[str] = None):
    """
    Decorator to log function performance

    Usage:
        @log_performance("extract_text")
        def extract_text(image):
            # ... code ...
    """
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            logger = logging.getLogger(func.__module__)
            operation = operation_name or func.__name__

            # Try to get request_id from kwargs or args
            request_id = kwargs.get('request_id', '-')

            start_time = time.time()
            logger.info(
                f"Starting: {operation}",
                extra={'request_id': request_id, 'operation': operation}
            )

            try:
                result = func(*args, **kwargs)
                duration_ms = (time.time() - start_time) * 1000
                logger.info(
                    f"Completed: {operation} ({duration_ms:.2f}ms)",
                    extra={'request_id': request_id, 'operation': operation, 'duration_ms': duration_ms}
                )
                return result
            except Exception as e:
                duration_ms = (time.time() - start_time) * 1000
                logger.error(
                    f"Failed: {operation} ({duration_ms:.2f}ms) - {str(e)}",
                    extra={'request_id': request_id, 'operation': operation, 'duration_ms': duration_ms},
                    exc_info=True
                )
                raise

        return wrapper
    return decorator


def setup_logging(
    log_level: str = "INFO",
    log_file: Optional[str] = None,
    use_json: bool = False,
    console_output: bool = True,
    max_bytes: int = 10 * 1024 * 1024,  # 10MB
    backup_count: int = 5
) -> None:
    """
    Setup application-wide logging configuration

    Args:
        log_level: Logging level (DEBUG, INFO, WARNING, ERROR, CRITICAL)
        log_file: Path to log file (None for no file logging)
        use_json: Use JSON formatter for structured logs
        console_output: Enable console output
        max_bytes: Maximum size of log file before rotation
        backup_count: Number of backup files to keep
    """
    # Create logs directory if it doesn't exist
    if log_file:
        log_path = Path(log_file)
        log_path.parent.mkdir(parents=True, exist_ok=True)

    # Get root logger
    root_logger = logging.getLogger()
    root_logger.setLevel(getattr(logging, log_level.upper()))

    # Clear existing handlers
    root_logger.handlers.clear()

    # Choose formatter
    if use_json:
        formatter = JSONFormatter()
    else:
        formatter = StructuredFormatter(
            fmt='%(timestamp)s - %(name)s - %(levelname)s - [%(request_id)s] - %(message)s [%(duration_ms)s]',
            datefmt='%Y-%m-%d %H:%M:%S'
        )

    # Console handler
    if console_output:
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(getattr(logging, log_level.upper()))
        console_handler.setFormatter(formatter)
        root_logger.addHandler(console_handler)

    # File handler with rotation
    if log_file:
        file_handler = RotatingFileHandler(
            log_file,
            maxBytes=max_bytes,
            backupCount=backup_count
        )
        file_handler.setLevel(getattr(logging, log_level.upper()))
        file_handler.setFormatter(formatter)
        root_logger.addHandler(file_handler)


def get_logger(name: str) -> logging.Logger:
    """
    Get a logger instance for a module

    Args:
        name: Logger name (typically __name__)

    Returns:
        Logger instance
    """
    return logging.getLogger(name)


class LoggerAdapter(logging.LoggerAdapter):
    """
    Custom adapter that adds request_id to all log messages
    """

    def process(self, msg, kwargs):
        # Add extra fields to kwargs
        if 'extra' not in kwargs:
            kwargs['extra'] = {}

        # Add request_id from adapter's extra dict
        if 'request_id' in self.extra:
            kwargs['extra']['request_id'] = self.extra['request_id']
        else:
            kwargs['extra']['request_id'] = '-'

        return msg, kwargs


def get_request_logger(logger: logging.Logger, request_id: str) -> LoggerAdapter:
    """
    Get a logger adapter that automatically includes request_id

    Args:
        logger: Base logger
        request_id: Request ID to include in all logs

    Returns:
        LoggerAdapter instance
    """
    return LoggerAdapter(logger, {'request_id': request_id})


# Example usage functions
def log_operation_start(logger: logging.Logger, operation: str, request_id: str, **kwargs):
    """Log the start of an operation"""
    extra = {'request_id': request_id, 'operation': operation}
    extra.update(kwargs)
    logger.info(f"[{request_id}] Starting: {operation}", extra=extra)


def log_operation_success(logger: logging.Logger, operation: str, request_id: str, duration_ms: float, **kwargs):
    """Log successful completion of an operation"""
    extra = {'request_id': request_id, 'operation': operation, 'duration_ms': duration_ms}
    extra.update(kwargs)
    logger.info(f"[{request_id}] Completed: {operation} ({duration_ms:.2f}ms)", extra=extra)


def log_operation_error(logger: logging.Logger, operation: str, request_id: str, error: Exception, duration_ms: float = None, **kwargs):
    """Log operation failure"""
    extra = {'request_id': request_id, 'operation': operation, 'error_type': type(error).__name__}
    if duration_ms:
        extra['duration_ms'] = duration_ms
    extra.update(kwargs)
    logger.error(f"[{request_id}] Failed: {operation} - {str(error)}", extra=extra, exc_info=True)


# Quick setup for common scenarios
def setup_production_logging(log_dir: str = "logs"):
    """Setup logging for production environment"""
    setup_logging(
        log_level="INFO",
        log_file=f"{log_dir}/app.log",
        use_json=True,
        console_output=False,
        max_bytes=50 * 1024 * 1024,  # 50MB
        backup_count=10
    )


def setup_development_logging(log_dir: str = "logs"):
    """Setup logging for development environment"""
    setup_logging(
        log_level="DEBUG",
        log_file=f"{log_dir}/dev.log",
        use_json=False,
        console_output=True,
        max_bytes=10 * 1024 * 1024,  # 10MB
        backup_count=3
    )
