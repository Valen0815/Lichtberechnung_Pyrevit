# -*- coding: utf-8 -*-
"""
Centralized logging utility for pyRevit Lichtberechnung.
Target environment: CPython 3.12 (pyRevit CEngines / Standard Engine).
Logs to %TEMP%/pyrevit_lichtberechnung.log.
Never throws exceptions (fail-safe).
"""

import os
import tempfile
import datetime
import traceback
import codecs

_LOG_FILE_PATH = os.path.join(tempfile.gettempdir(), "pyrevit_lichtberechnung.log")
_LAST_ERROR = None
_MAX_LOG_SIZE = 5 * 1024 * 1024  # 5 MB


def get_log_file_path():
    """Returns absolute path to the log file."""
    return _LOG_FILE_PATH


def get_last_error():
    """Returns the last logged error message, or None."""
    global _LAST_ERROR
    return _LAST_ERROR


def clear_last_error():
    """Clears the last error state."""
    global _LAST_ERROR
    _LAST_ERROR = None


def _write_log(level, message, exc=None):
    global _LAST_ERROR
    try:
        now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        if isinstance(message, bytes):
            try:
                message = message.decode("utf-8")
            except Exception:
                message = message.decode("latin-1", errors="replace")
        elif not isinstance(message, (str, type(u""))):
            message = str(message)

        log_line = u"[{}] [{}] {}".format(now_str, level, message)

        if exc is not None:
            if isinstance(exc, Exception):
                tb_lines = traceback.format_exception(type(exc), exc, getattr(exc, "__traceback__", None))
                tb_str = u"".join([line.decode("utf-8", errors="replace") if isinstance(line, bytes) else line for line in tb_lines])
                log_line += u"\n" + tb_str
            else:
                log_line += u"\n" + str(exc)

        if level == "ERROR":
            _LAST_ERROR = message

        # Check file size rotation
        try:
            if os.path.exists(_LOG_FILE_PATH) and os.path.getsize(_LOG_FILE_PATH) > _MAX_LOG_SIZE:
                bak_path = _LOG_FILE_PATH + ".bak"
                if os.path.exists(bak_path):
                    os.remove(bak_path)
                os.rename(_LOG_FILE_PATH, bak_path)
        except Exception:
            pass

        with codecs.open(_LOG_FILE_PATH, "a", encoding="utf-8") as f:
            f.write(log_line + u"\n")

    except Exception:
        # Fail-safe: Never crash host application due to logging
        pass


def log_debug(message):
    _write_log("DEBUG", message)


def log_info(message):
    _write_log("INFO", message)


def log_warning(message):
    _write_log("WARN", message)


def log_error(message, exc=None):
    _write_log("ERROR", message, exc)
