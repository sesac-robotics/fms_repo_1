"""Check both supported FMS entry points without opening a window."""

import runpy
import tomllib
from importlib.metadata import EntryPoint
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch


class FmsEntryTest(TestCase):
    def test_console_script_calls_the_qt_runner(self) -> None:
        project = Path(__file__).resolve().parents[1] / 'pyproject.toml'
        target = tomllib.loads(project.read_text(encoding='utf-8'))['project'][
            'scripts'
        ]['amo-fms']
        entry = EntryPoint('amo-fms', target, 'console_scripts')
        with patch('amo_fms.fms_entry.run', return_value=7) as run:
            self.assertEqual(entry.load()(), 7)
        run.assert_called_once_with()

    def test_module_exit_code_comes_from_the_qt_runner(self) -> None:
        with (
            patch('amo_fms.fms_entry.run', return_value=8) as run,
            self.assertRaises(SystemExit) as exited,
        ):
            runpy.run_module('amo_fms', run_name='__main__')
        self.assertEqual(exited.exception.code, 8)
        run.assert_called_once_with()
