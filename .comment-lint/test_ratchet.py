import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from check import check, measure, over_budget


class CommentRatchetTests(unittest.TestCase):
    def test_zero_budget_rejects_comments_in_new_files(self):
        name, source = "new.py", b"x = 1  # explanation\n"
        self.assertTrue(over_budget(measure(name, source), [0, 0]))

    def test_directives_and_comment_spelling_in_literals_are_accepted(self):
        name, source = "script.sh", b"#!/bin/bash\n# shellcheck disable=SC2086\nprintf '%s' \"a#b\"\n"
        self.assertEqual(measure(name, source), [0, 0])

    def test_count_and_line_limits_hold_independently(self):
        self.assertTrue(over_budget([2, 2], [1, 3]))
        self.assertTrue(over_budget([1, 2], [1, 1]))
        self.assertFalse(over_budget([1, 1], [1, 1]))
        self.assertFalse(over_budget([0, 0], [1, 1]))

    def test_check_and_tighten_do_not_grandfather_new_comments(self):
        name, source = "new.py", b"x = 1  # explanation\n"
        count = measure(name, source)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init", "--quiet", str(root)], check=True)
            baseline = root / ".comment-ratchet.json"
            baseline.write_text("{}\n")
            (root / name).write_bytes(source)
            self.assertEqual(check(root, tighten=True), 1)
            self.assertEqual(json.loads(baseline.read_text()), {})
            baseline.write_text(json.dumps({name: [count[0] + 1, count[1] + 1]}))
            self.assertEqual(check(root, tighten=True), 0)
            self.assertEqual(json.loads(baseline.read_text()), {name: count})
            (root / name).write_bytes(b"")
            self.assertEqual(check(root, tighten=True), 0)
            self.assertEqual(json.loads(baseline.read_text()), {})

    def test_bash_heredoc_and_parameter_length_are_not_comments(self):
        source = b"#!/bin/bash\nprintf '%s' \"${#var}\"\ncat <<'END'\n# payload\nEND\n# one comment\n"
        self.assertEqual(measure("bin/script", source), [1, 1])

    def test_python_ignores_a_type_directive_and_counts_an_explanation(self):
        self.assertEqual(measure("file.py", b"x = 1  # type: ignore\ny = '# text'  # one comment\n"), [1, 1])


if __name__ == "__main__":
    unittest.main()
