# -*- coding: utf-8 -*-
import unittest
import os
from core.logger import (
    log_info, log_warning, log_error, log_debug,
    get_last_error, clear_last_error, get_log_file_path
)


class TestLogger(unittest.TestCase):
    def setUp(self):
        clear_last_error()

    def test_log_functions(self):
        log_info(u"Test info message")
        log_warning(u"Test warning message")
        log_debug(u"Test debug message")
        self.assertIsNone(get_last_error())

        log_error(u"Test error occurred")
        self.assertEqual(get_last_error(), u"Test error occurred")

        clear_last_error()
        self.assertIsNone(get_last_error())

    def test_log_with_exception(self):
        try:
            1 / 0
        except ZeroDivisionError as ex:
            log_error(u"Division failed", exc=ex)

        self.assertEqual(get_last_error(), u"Division failed")
        log_path = get_log_file_path()
        self.assertTrue(os.path.exists(log_path))


if __name__ == "__main__":
    unittest.main()
