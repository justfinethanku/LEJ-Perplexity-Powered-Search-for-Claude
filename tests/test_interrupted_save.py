"""Check recovery after an interrupted local Markdown write."""

from contextlib import contextmanager
import os
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import Mock, patch


WRITER = Path(__file__).resolve().parents[1] / 'plugins/lej-pp-search/scripts/write-research.py'


class InterruptedSaveTests(unittest.TestCase):
    def test_failed_save_leaves_only_prior_notes_and_retry_writes_one_complete_note(self):
        save = runpy.run_path(str(WRITER))['save_research']
        project = tempfile.TemporaryDirectory()
        self.addCleanup(project.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(project.name)

        previous = Path(save('notes', 'Earlier note'))
        fdopen = os.fdopen

        @contextmanager
        def interrupted_output(*args, **kwargs):
            with fdopen(*args, **kwargs) as stream:
                def write(text):
                    stream.write(text[:4])
                    stream.flush()
                    raise OSError('Write interrupted')

                yield Mock(write=write)

        with patch.object(os, 'fdopen', interrupted_output):
            with self.assertRaisesRegex(OSError, 'Write interrupted'):
                save('notes', 'New complete note')

        self.assertEqual(list(previous.parent.iterdir()), [previous])
        retry = Path(save('notes', 'New complete note'))
        self.assertCountEqual(previous.parent.iterdir(), [previous, retry])
        self.assertEqual(previous.read_text(encoding='utf-8'), 'Earlier note')
        self.assertEqual(retry.read_text(encoding='utf-8'), 'New complete note')
