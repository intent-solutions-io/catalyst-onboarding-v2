"""Host-side integration checks for Git index handling and Beads hook chaining (no database)."""

import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest

from scripts.install_fast_checks import install_chain

CHECKER = Path(__file__).with_name("check_staged.py")
RUFF = shutil.which("ruff")


class StagedChecks(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.git("init", "-q")
        self.git("config", "core.hooksPath", str(self.root / ".git/hooks"))
        self.git("config", "user.name", "Synthetic Checker")
        self.git("config", "user.email", "checker@example.test")
        version = subprocess.check_output([RUFF, "--version"], text=True).split()[1]
        self.write("requirements/lint.txt", f"ruff=={version}\n")
        self.write("pyproject.toml", '[tool.ruff]\ntarget-version = "py314"\n')
        self.git("add", ".")
        self.git("commit", "-qm", "Synthetic baseline")

    def git(self, *args):
        return subprocess.run(
            ["git", *args], cwd=self.root, check=True, capture_output=True, text=True
        )

    def write(self, name, content):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
        return path

    def check(self):
        return subprocess.run(
            [sys.executable, str(CHECKER), "--ruff", RUFF],
            cwd=self.root,
            capture_output=True,
            text=True,
        )

    def test_staged_content_and_literal_filenames_are_checked_instead_of_dirty_working_files(
        self,
    ):
        name = "space and [brackets].py"
        self.write(name, "answer = 1\n")
        self.git("add", "--", name)
        self.write(name, "answer = undefined_name\n")
        result = self.check()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("1 staged Python file(s) passed", result.stdout)

    def test_invalid_staged_code_is_refused_even_when_the_working_file_is_fixed(self):
        self.write("sample.py", "answer = undefined_name\n")
        self.git("add", "sample.py")
        self.write("sample.py", "answer = 1\n")
        result = self.check()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("F821", result.stdout + result.stderr)

    def test_per_file_rules_resolve_from_the_staged_project_root(self):
        self.write(
            "pyproject.toml",
            '[tool.ruff]\ntarget-version = "py314"\n'
            '[tool.ruff.lint.per-file-ignores]\n"tests/*" = ["F811"]\n',
        )
        content = (
            "from fixtures import cl  # noqa: F401\n\n\ndef use(cl):\n    return cl\n"
        )
        self.write("tests/sample.py", content)
        self.git("add", ".")
        result = self.check()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        # The same fixture shadowing is still refused outside the configured test directory.
        self.write("sample.py", content)
        self.git("add", "sample.py")
        result = self.check()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("F811", result.stdout + result.stderr)

    def test_formatting_and_whitespace_fail_before_commit(self):
        self.write("sample.py", "answer=1\n")
        self.git("add", "sample.py")
        self.assertNotEqual(self.check().returncode, 0)
        self.git("reset", "-q", "--", "sample.py")
        self.write("notes.md", "trailing whitespace  \n")
        self.git("add", "notes.md")
        self.assertNotEqual(self.check().returncode, 0)

    def test_deleted_python_and_prose_do_not_need_python_tools(self):
        self.write("sample.py", "answer = 1\n")
        self.git("add", "sample.py")
        self.git("commit", "-qm", "Synthetic file")
        self.git("rm", "-q", "sample.py")
        self.write("notes.md", "A synthetic note.\n")
        self.git("add", "notes.md")
        result = subprocess.run(
            [sys.executable, str(CHECKER), "--ruff", "/missing/ruff"],
            cwd=self.root,
            capture_output=True,
            text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_version_drift_and_python_symlinks_are_refused(self):
        self.write("sample.py", "answer = 1\n")
        self.write("requirements/lint.txt", "ruff==0.0.0\n")
        self.git("add", ".")
        self.assertNotEqual(self.check().returncode, 0)
        self.git("reset", "-q", "--", "requirements/lint.txt")
        os.symlink("sample.py", self.root / "link.py")
        self.git("add", "link.py")
        result = self.check()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("non-regular staged Python file", result.stderr)

    def test_hook_installation_preserves_beads_and_runs_prior_hook_first(self):
        hooks = self.root / ".git/hooks"
        shim = hooks / "pre-commit"
        shim.write_text(
            '#!/bin/sh\n# bd hooks run pre-commit\nexec "$(dirname "$0")/pre-commit.old"\n'
        )
        shim.chmod(0o755)
        original_shim = shim.read_bytes()
        log = self.root / "order"
        prior = hooks / "pre-commit.old"
        prior.write_text(f"#!/bin/sh\nprintf prior > {shlex.quote(str(log))}\n")
        prior.chmod(0o755)
        original_prior = prior.read_bytes()
        checker = self.write(
            "probe.py",
            f"from pathlib import Path\np=Path({str(log)!r})\np.write_text(p.read_text()+'-checker')\n",
        )
        install_chain(hooks, checker, Path(sys.executable))
        install_chain(hooks, checker, Path(sys.executable))
        result = subprocess.run([str(shim)], cwd=self.root)
        self.assertEqual(result.returncode, 0)
        self.assertEqual(log.read_text(), "prior-checker")
        self.assertEqual(shim.read_bytes(), original_shim)
        self.assertEqual(
            (hooks / "pre-commit.before-catalyst").read_bytes(), original_prior
        )
        # A previous hook's refusal propagates and prevents the checker.
        (hooks / "pre-commit.before-catalyst").write_text("#!/bin/sh\nexit 9\n")
        self.assertEqual(subprocess.run([str(shim)], cwd=self.root).returncode, 9)


class ImplementationBranchChecks(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.checkout = self.root / "checkout"
        self.tracker = self.root / "tracker"
        (self.tracker / ".beads").mkdir(parents=True)
        self.bead = "catalyst-v2-abc.12"
        self.origin = (
            "https://github.com/intent-solutions-io/catalyst-onboarding-v2.git"
        )
        subprocess.run(["git", "init", "-q", str(self.checkout)], check=True)
        self.git("config", "core.hooksPath", str(self.root / "empty-hooks"))
        self.git("remote", "add", "origin", self.origin)
        self.git(
            "-c",
            "user.name=Fixture",
            "-c",
            "user.email=fixture@example.test",
            "commit",
            "--allow-empty",
            "-qm",
            "Synthetic commit",
        )
        # The host regression uses real Git refs and synthetic read-only bd responses.
        fake = self.root / "bd"
        fake.write_text(
            f"#!{sys.executable}\n"
            "from pathlib import Path\nimport json, sys\n"
            "assert sys.argv[1:3] == ['--sandbox', '--readonly'] and sys.argv[-1] == '--json'\n"
            "rows = json.loads(Path('responses.json').read_text())\n"
            "print(json.dumps(rows[' '.join(sys.argv[3:-1])]))\n"
        )
        fake.chmod(0o755)
        self.rows = {
            "where": {"prefix": "catalyst-v2", "path": str(self.tracker / ".beads")},
            "dolt remote list": [
                {"name": "origin", "url": "git+" + self.origin, "status": "ok"}
            ],
            "show " + self.bead: [{"id": self.bead, "status": "in_progress"}],
        }
        self.branch("fix/" + self.bead + "-preserve-signatures")

    def git(self, *args):
        return subprocess.run(
            ["git", *args], cwd=self.checkout, check=True, capture_output=True
        )

    def branch(self, name):
        self.git("switch", "-C", name, "HEAD")

    def check(self):
        (self.tracker / "responses.json").write_text(json.dumps(self.rows))
        return subprocess.run(
            [
                sys.executable,
                str(CHECKER.with_name("check_implementation_branch.py")),
                self.bead,
                "--tracker-workspace",
                str(self.tracker),
            ],
            cwd=self.checkout,
            env={
                **os.environ,
                "PATH": str(self.root) + os.pathsep + os.environ["PATH"],
            },
            capture_output=True,
            text=True,
        )

    def assert_refused(self):
        result = self.check()
        self.assertEqual(result.returncode, 1)
        self.assertIn("Branch association refused", result.stderr)

    def test_allowed_branch_types_and_exact_active_child(self):
        for kind in ("feat", "fix", "refactor", "docs", "test", "security"):
            with self.subTest(kind=kind):
                self.branch(f"{kind}/{self.bead}-review")
                result = self.check()
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(self.bead, result.stdout)

    def test_detached_main_wrong_issue_and_invalid_scope_refuse(self):
        for name in (
            "main",
            "fix/old-feature",
            "chore/" + self.bead + "-review",
            "fix/catalyst-v2-abc-review",
            "fix/" + self.bead + "3-review",
            "fix/" + self.bead,
            "fix/" + self.bead + "-",
            "fix/" + self.bead + "-part/nested",
        ):
            with self.subTest(name=name):
                self.branch(name)
                self.assert_refused()
        self.git("switch", "--detach", "HEAD")
        self.assert_refused()
        self.git("switch", "--orphan", "fix/" + self.bead + "-unborn")
        self.assert_refused()

    def test_tracker_identity_exact_result_and_activity_are_required(self):
        key = "show " + self.bead
        valid = self.rows[key]
        for records in (
            [],
            valid * 2,
            [{"id": "catalyst-v2-abc", "status": "in_progress"}],
            [{"id": self.bead, "status": "open"}],
            [{"id": self.bead, "status": "closed"}],
        ):
            with self.subTest(records=records):
                self.rows[key] = records
                self.assert_refused()
        self.rows[key] = valid
        self.rows["where"]["path"] = str(self.root / ".beads")
        self.assert_refused()
        self.rows["where"]["path"] = str(self.tracker / ".beads")
        self.rows["dolt remote list"][0]["url"] = self.origin.replace(
            "intent-solutions-io", "other-project"
        )
        self.assert_refused()
        self.rows["dolt remote list"][0]["url"] = self.origin
        self.git(
            "remote",
            "set-url",
            "origin",
            self.origin.replace("intent-solutions-io", "other-project"),
        )
        self.assert_refused()


class CommitEvidenceChecks(unittest.TestCase):
    bead = "catalyst-v2-abc.12"
    message = """fix(mail): preserve pending receipt

Why: Resolve the pending receipt.
What: Retain the existing reservation after interruption.
Architecture: The worker keeps the original ledger action.
Verification: Targeted interruption test passed. Live delivery remains unknown.
Risk and rollback: Revert the code after reconciliation. An SMTP acceptance persists.
Refs: catalyst-v2-abc.12.
Prepared-by: Synthetic engineering preparer
Directed-by: Synthetic decision A
"""

    def setUp(self):
        fixture = tempfile.TemporaryDirectory()
        self.addCleanup(fixture.cleanup)
        self.root = Path(fixture.name)
        self.git("init", "-q")
        self.git("config", "core.hooksPath", str(self.root / "empty-hooks"))
        self.git("config", "user.name", "Commit fixture")
        self.git("config", "user.email", "commit@example.test")
        self.base = self.commit("Synthetic historical baseline")

    def git(self, *args, message=None):
        return subprocess.run(
            ["git", *args],
            cwd=self.root,
            text=True,
            input=message,
            capture_output=True,
            check=True,
        ).stdout.strip()

    def commit(self, message):
        self.git("commit", "--allow-empty", "-q", "-F", "-", message=message)
        return self.git("rev-parse", "HEAD")

    def check(self, base, head):
        return subprocess.run(
            [
                sys.executable,
                str(CHECKER.with_name("check_commit_evidence.py")),
                "--base",
                base,
                "--head",
                head,
                "--bead",
                self.bead,
            ],
            cwd=self.root,
            text=True,
            capture_output=True,
        )

    def test_checks_source_range_before_squash_and_keeps_authorship_intact(self):
        self.commit(self.message)
        head = self.commit("""docs(guide): correct spelling

Why: Typo.
What: Correct one misspelling.
Architecture: Unchanged.
Verification: Proofread the changed sentence.
Risk and rollback: Editorial only. Restore the previous spelling.
Refs: catalyst-v2-abc.12
Prepared-by: Git author (human).
Directed-by: Author under the existing editorial remit.
""")
        original = self.git("cat-file", "commit", head)
        result = self.check(self.base, head)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("2 source commit(s)", result.stdout)
        self.assertEqual(self.git("cat-file", "commit", head), original)

    def test_an_earlier_incomplete_commit_cannot_hide_behind_a_valid_final_commit(self):
        bad = self.commit(
            self.message.replace(
                "Risk and rollback: Revert the code after reconciliation. An SMTP acceptance persists.",
                "Risk and rollback:",
            )
        )
        head = self.commit(self.message)
        result = self.check(self.base, head)
        self.assertEqual(result.returncode, 1)
        self.assertIn(bad, result.stderr)
        self.assertIn("missing content in Risk and rollback", result.stderr)
        self.assertNotIn("SMTP", result.stderr)
        for base, tip in [(head, head), (head, self.base), ("HEAD~2", head)]:
            with self.subTest(base=base, tip=tip):
                self.assertEqual(self.check(base, tip).returncode, 1)

    def test_placeholders_wrong_child_and_attribution_claims_are_distinct(self):
        from scripts.check_commit_evidence import check_message

        for old, new in [
            ("fix(mail): preserve pending receipt", "preserve pending receipt"),
            ("Resolve the pending receipt.", "<problem or approved requirement>"),
            ("Refs: catalyst-v2-abc.12.", "Refs: catalyst-v2-abc.123"),
            (
                "Prepared-by: Synthetic engineering preparer",
                "Co-authored-by: Synthetic author",
            ),
            ("Directed-by: Synthetic decision A", "Reviewed-by: Synthetic engineer"),
            ("Why: Resolve the pending receipt.", "Why: A\nWhy: B"),
            (
                "Directed-by: Synthetic decision A",
                "Directed-by: Synthetic decision A\nBead: catalyst-v2-wrong",
            ),
        ]:
            with self.subTest(old=old):
                with self.assertRaises(ValueError):
                    check_message(self.message.replace(old, new), self.bead)


if __name__ == "__main__":
    unittest.main()
