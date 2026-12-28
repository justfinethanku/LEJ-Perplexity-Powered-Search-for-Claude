"""Check recovery after an interrupted local Markdown write."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import os
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import Mock, patch
from uuid import UUID


WRITER = Path(__file__).resolve().parents[1] / 'plugins/lej-pp-search/scripts/write-research.py'


class InterruptedSaveTests(unittest.TestCase):
    def setUp(self):
        project = tempfile.TemporaryDirectory()
        self.addCleanup(project.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(project.name)
        self.save = runpy.run_path(str(WRITER))['save_research']

    def test_reader_sees_only_complete_markdown_notes(self):
        previous = Path(self.save('notes', 'Earlier note'))
        fdopen = os.fdopen
        snapshots = []

        def read_notes():
            return {p: p.read_text(encoding='utf-8') for p in previous.parent.glob('*.md')}

        @contextmanager
        def paused_output(*args, **kwargs):
            with fdopen(*args, **kwargs) as stream:
                def write(text):
                    stream.write(text[:4])
                    stream.flush()
                    snapshots.append(reader.submit(read_notes).result())
                    return 4 + stream.write(text[4:])

                yield Mock(write=write)

        with ThreadPoolExecutor(max_workers=1) as reader, patch.object(os, 'fdopen', paused_output):
            current = Path(self.save('notes', 'New complete note'))

        self.assertEqual(snapshots, [{previous: 'Earlier note'}])
        self.assertEqual(read_notes(), {previous: 'Earlier note', current: 'New complete note'})
        self.assertCountEqual(previous.parent.iterdir(), [previous, current])

    def test_overlapping_saves_return_their_own_complete_notes_for_one_title(self):
        directory = Path('.perplexity-research')
        slow = '# Paper boats\n\nAmber sail ⛵\n'
        fast = '# Paper boats\n\nIndigo sail π\n'
        fast_path = None
        fdopen = os.fdopen

        def read_notes():
            return {p: p.read_text(encoding='utf-8') for p in directory.glob('*.md')}

        @contextmanager
        def paused_output(*args, **kwargs):
            with fdopen(*args, **kwargs) as stream:
                def write(text):
                    nonlocal fast_path
                    if text != slow:
                        return stream.write(text)
                    count = stream.write(text[:6])
                    stream.flush()
                    fast_path = Path(worker.submit(self.save, 'paper-boats', fast).result(timeout=5))
                    self.assertEqual(read_notes(), {fast_path: fast})
                    return count + stream.write(text[count:])

                yield Mock(write=write)

        with ThreadPoolExecutor(max_workers=1) as worker, patch.object(os, 'fdopen', paused_output):
            slow_path = Path(self.save('paper-boats', slow))

        self.assertNotEqual(slow_path, fast_path)
        self.assertEqual(read_notes(), {fast_path: fast, slow_path: slow})
        self.assertCountEqual(directory.iterdir(), [fast_path, slow_path])

    def test_name_collision_preserves_existing_note(self):
        fixed = UUID(int=1)
        with patch('uuid.uuid4', return_value=fixed):
            previous = self.save('notes', 'Earlier note')
            self.assertEqual(previous, f'.perplexity-research/notes-{fixed.hex}.md')
            with self.assertRaises(FileExistsError):
                self.save('notes', 'New complete note')

        self.assertEqual(list(Path(previous).parent.iterdir()), [Path(previous)])
        self.assertEqual(Path(previous).read_text(encoding='utf-8'), 'Earlier note')

    def test_failed_publication_discards_only_the_staged_note(self):
        previous = Path(self.save('notes', 'Earlier note'))
        with patch.object(os, 'link', side_effect=OSError('Cannot publish')):
            with self.assertRaisesRegex(OSError, 'Cannot publish'):
                self.save('notes', 'New complete note')

        self.assertEqual(list(previous.parent.iterdir()), [previous])
        self.assertEqual(previous.read_text(encoding='utf-8'), 'Earlier note')

    def test_failed_save_leaves_only_prior_notes_and_retry_writes_one_complete_note(self):
        previous = Path(self.save('notes', 'Earlier note'))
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
                self.save('notes', 'New complete note')

        self.assertEqual(list(previous.parent.iterdir()), [previous])
        retry = Path(self.save('notes', 'New complete note'))
        self.assertCountEqual(previous.parent.iterdir(), [previous, retry])
        self.assertEqual(previous.read_text(encoding='utf-8'), 'Earlier note')
        self.assertEqual(retry.read_text(encoding='utf-8'), 'New complete note')
