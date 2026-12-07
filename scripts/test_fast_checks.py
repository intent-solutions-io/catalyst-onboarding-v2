"""Host-side integration checks for Git index handling and Beads hook chaining (no database)."""

import json
from contextlib import chdir
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts import ci_shadow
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


class PullRequestHandoffChecks(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.bead = "catalyst-v2-abc.12"
        self.report = "000-docs/000-aars/121-AA-AACR-synthetic.md"

        def git(*args):
            return subprocess.check_output(
                ["git", *args], cwd=self.root, text=True, stderr=subprocess.DEVNULL
            ).strip()

        git("init", "-q")
        git("config", "core.hooksPath", str(self.root / "empty-hooks"))
        git("config", "user.name", "Handoff fixture")
        git("config", "user.email", "handoff@example.test")
        git("commit", "--allow-empty", "-qm", "Synthetic baseline")
        self.base = git("rev-parse", "HEAD")
        self.git = git
        self.head = "1" * 40
        self.tree = "2" * 40
        self.body = f"""[Candidate report 121](https://github.com/intent-solutions-io/catalyst-onboarding-v2/blob/{self.head}/{self.report})

Traceability: implementation `{self.bead}`, previous integrated main `{self.base}`.
Reviewed candidate HEAD `{self.head}`, tree `{self.tree}`.
Business acceptance: The corrected example names the existing command.
Verification: Reviewed the editorial diff. Hosted checks are pending.
Migration: Sentence-only edit, no database change.
Privacy: Only a public command example changed.
Release prerequisites: No deployed artifact is involved.
Rollback and external effects: Restore the previous sentence; there is no external call.
Merge route: owner-exact
"""

        self.body = self.pin_report(self.body)

    def pin_report(self, body):
        path = self.root / self.report
        path.parent.mkdir(parents=True, exist_ok=True)
        lines = body.split("Business acceptance: ", 1)[1].split("Merge route: ", 1)[0]
        path.write_text("# Candidate\n\n## PR handoff\n\nBusiness acceptance: " + lines)
        self.git("add", "--", self.report)
        self.git("commit", "-qm", "Add phase-specific synthetic evidence")
        old_head, old_tree = self.head, self.tree
        self.head = self.git("rev-parse", "HEAD")
        self.tree = self.git("rev-parse", "HEAD^{tree}")
        return body.replace(old_head, self.head).replace(old_tree, self.tree)

    def check(self, body, route="owner-exact"):
        file = self.root / "pr.md"
        file.write_text(body)
        return subprocess.run(
            [
                sys.executable,
                str(CHECKER.with_name("check_pr_handoff.py")),
                "--body",
                str(file),
                "--base",
                self.base,
                "--head",
                self.head,
                "--bead",
                self.bead,
                "--report",
                self.report,
                "--merge-route",
                route,
            ],
            cwd=self.root,
            text=True,
            capture_output=True,
        )

    def test_compact_handoff_and_consequential_unknowns_can_reach_draft(self):
        result = self.check(self.body)
        self.assertEqual(result.returncode, 0, result.stderr)
        high = (
            self.body.replace(
                "The corrected example names the existing command.",
                "Scope-bound hold verified; independent release acceptance outstanding.",
            )
            .replace(
                "Reviewed the editorial diff.",
                "A synthetic interrupt test passed; live effects remain unverified.",
            )
            .replace(
                "Sentence-only edit, no database change.",
                "Nullable column requires forward and reverse rehearsals.",
            )
            .replace(
                "Only a public command example changed.",
                "Unknown provider retention; privacy lead owns the hold.",
            )
            .replace(
                "No deployed artifact is involved.",
                "Release owner must verify restore and privacy prerequisites before deployment.",
            )
            .replace(
                "Restore the previous sentence; there is no external call.",
                "A rollback preserves accepted SMTP attempts. Reconcile unknown delivery before any fresh send.",
            )
            .replace("owner-exact", "reserved-stop")
        )
        high = self.pin_report(high)
        result = self.check(high, "reserved-stop")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.check(high, "delegated-intermediate").returncode, 1)

    def test_fields_and_refs_must_be_visible_and_bound_to_the_exact_candidate(self):
        link = self.body.splitlines()[0]
        cases = [
            (link, "!" + link),
            (link, "`" + link + "`"),
            (
                "Sentence-only edit, no database change.",
                "Unrelated migration was approved.",
            ),
            (
                "implementation `" + self.bead + "`",
                "implementation `" + self.bead + "3`",
            ),
            (
                "previous integrated main `" + self.base + "`",
                "previous integrated main `" + self.head + "`",
            ),
            (
                "Reviewed candidate HEAD `" + self.head + "`",
                "Reviewed candidate HEAD `" + self.base + "`",
            ),
            ("tree `" + self.tree + "`", "tree `" + self.head + "`"),
            ("/blob/" + self.head + "/", "/blob/main/"),
            (
                "Migration: Sentence-only edit, no database change.",
                "<!-- Migration: checked -->",
            ),
            ("Privacy: Only a public command example changed.", "Privacy: unknown"),
            (
                "Release prerequisites: No deployed artifact is involved.",
                "```text\nRelease prerequisites: example\n```",
            ),
            (
                "Business acceptance: The corrected example names the existing command.",
                "> Business acceptance: quoted example",
            ),
            (
                "Merge route: owner-exact",
                "Merge route: owner-exact\nMerge route: delegated-intermediate",
            ),
        ]
        for before, after in cases:
            with self.subTest(before=before):
                result = self.check(self.body.replace(before, after))
                self.assertEqual(result.returncode, 1)
                self.assertIn("PR handoff refused", result.stderr)


class EngineeringClosureChecks(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.data = self.root / "fixture.json"
        self.bead = "catalyst-v2-sample"
        self.owed = "catalyst-v2-9kg.78.4"
        self.origin = "https://github.com/intent-solutions-io/catalyst-onboarding-v2"
        self.report = "000-docs/000-aars/122-AA-AACR-fixture.md"
        self.env = {
            **os.environ,
            "PATH": str(self.root) + os.pathsep + os.environ["PATH"],
        }
        realgit = shutil.which("git")
        self.git = lambda *cmd: subprocess.check_output(
            [realgit, *cmd], cwd=self.root, text=True, stderr=subprocess.DEVNULL
        ).strip()
        self.git("init", "-q")
        self.git("config", "core.hooksPath", str(self.root / "unused-hooks"))
        self.git("config", "user.name", "Closure fixture")
        self.git("config", "user.email", "example@example.test")
        self.git("remote", "add", "origin", self.origin)
        self.git("commit", "--allow-empty", "-qm", "Synthetic base")
        self.base = self.git("rev-parse", "HEAD")
        for tool, script in {
            "bd": "assert args[:2]==['--sandbox','--readonly'] and args[-1]=='--json'\nprint(json.dumps(data[' '.join(args[2:-1])]))",
            "git": f"if 'ls-remote' in args:\n assert args[-3:]==['ls-remote','origin','refs/heads/main']; print(data['remote']+'\\trefs/heads/main')\nelse:\n os.execv({realgit!r}, [{realgit!r},*args])",
            "gh": "assert args[:4]==['pr','view','42','--repo']; print(json.dumps(data['pr']))",
        }.items():
            executable = self.root / tool
            executable.write_text(
                f"#!{sys.executable}\nimport json, os, sys\nfrom pathlib import Path\nargs=sys.argv[1:]\ndata=json.loads(Path({str(self.data)!r}).read_text())\n"
                + script
                + "\n"
            )
            executable.chmod(0o755)
        self.selected = {
            "id": self.bead,
            "title": "Correct governance evidence",
            "status": "in_progress",
            "description": "Verify the closure contract.",
            "acceptance_criteria": "Publish the canonical corrective report, two exact-revision reviews and all applicable hosted checks. Record production HOLD.",
        }
        self.follow = {
            "id": self.owed,
            "title": "Restore",
            "status": "in_progress",
            "description": "Custodian and verifier own the independent restore.",
            "acceptance_criteria": "Observe a protected restore.",
            "assignee": "synthetic-recovery-operator",
        }
        self.rows = {
            "where": {"prefix": "catalyst-v2", "path": str(self.root / ".beads")},
            "dolt remote list": [
                {"name": "origin", "url": "git+" + self.origin, "status": "ok"}
            ],
            "show " + self.bead: [self.selected],
            "show " + self.owed: [self.follow],
        }
        original = self.run_gate("--snapshot")
        self.assertEqual(original.returncode, 0, original.stderr)
        path = self.root / self.report
        path.parent.mkdir(parents=True)
        path.write_text("# Synthetic report\n\n" + original.stdout)
        self.git("add", "--", self.report)
        self.git("commit", "-qm", "Synthetic candidate")
        self.head = self.git("rev-parse", "HEAD")
        self.integrated = self.git(
            "commit-tree",
            self.git("rev-parse", "HEAD^{tree}"),
            "-p",
            self.base,
            "-m",
            "Synthetic reviewed squash",
        )
        self.git("update-ref", "refs/remotes/origin/main", self.integrated)
        self.rows["pr"] = {
            "number": 42,
            "state": "MERGED",
            "baseRefName": "main",
            "baseRefOid": self.base,
            "headRefOid": self.head,
            "headRefName": "docs/" + self.bead + "-closure",
            "mergeCommit": {"oid": self.integrated},
            "body": f"[Candidate report 122]({self.origin}/blob/{self.head}/{self.report})",
        }
        self.rows["remote"] = self.integrated
        self.args = [
            "--pr",
            "42",
            "--candidate",
            self.head,
            "--base",
            self.base,
            "--integrated",
            self.integrated,
            "--report",
            self.report,
        ]

    def run_gate(self, *args):
        self.data.write_text(json.dumps(self.rows))
        return subprocess.run(
            [
                sys.executable,
                str(CHECKER.with_name("check_engineering_closure.py")),
                "--tracker-workspace",
                str(self.root),
                "--bead",
                self.bead,
                *args,
            ],
            cwd=self.root,
            env=self.env,
            text=True,
            capture_output=True,
        )

    def test_integrated_engineering_scope_with_an_accountable_open_operation(self):
        self.follow.update(status="blocked", notes="New operational observation")
        result = self.run_gate(*self.args)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("remains open", result.stdout)
        self.assertEqual(self.git("rev-parse", "HEAD"), self.head)

    def test_missing_obligation_or_in_scope_operational_criteria_hold_closure(self):
        for record, key, value in [
            (
                self.selected,
                "acceptance_criteria",
                self.selected["acceptance_criteria"]
                + " Verify live recipient delivery.",
            ),
            (
                self.selected,
                "description",
                "The initiative includes an applicant business outcome.",
            ),
            (self.follow, "status", "closed"),
            (self.follow, "assignee", ""),
            (self.follow, "assignee", "other"),
            (
                self.follow,
                "acceptance_criteria",
                "An unreviewed replacement obligation.",
            ),
        ]:
            with self.subTest(key=key, value=value):
                old = record[key]
                record[key] = value
                self.assertEqual(self.run_gate(*self.args).returncode, 1)
                record[key] = old
        self.rows["show " + self.owed] = []
        self.assertEqual(self.run_gate(*self.args).returncode, 1)

    def test_draft_different_tree_or_changed_main_cannot_settle_the_bead(self):
        for key, value in [
            ("state", "OPEN"),
            ("baseRefOid", self.head),
            ("headRefName", "docs/catalyst-v2-other-case"),
            ("body", "different report"),
        ]:
            with self.subTest(key=key):
                old = self.rows["pr"][key]
                self.rows["pr"][key] = value
                self.assertEqual(self.run_gate(*self.args).returncode, 1)
                self.rows["pr"][key] = old
        self.rows["remote"] = self.base
        self.assertEqual(self.run_gate(*self.args).returncode, 1)
        alternate = self.git(
            "commit-tree",
            self.git("rev-parse", self.base + "^{tree}"),
            "-p",
            self.base,
            "-m",
            "Different content",
        )
        self.rows["remote"] = alternate
        self.rows["pr"]["mergeCommit"]["oid"] = alternate
        self.git("update-ref", "refs/remotes/origin/main", alternate)
        args = self.args.copy()
        args[args.index(self.integrated)] = alternate
        self.assertEqual(self.run_gate(*args).returncode, 1)


class InterruptedCheckoutChecks(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.bead = "catalyst-v2-example.2"
        self.git("init", "-q", "-b", "docs/" + self.bead + "-work")
        self.git("config", "core.hooksPath", str(self.root / "no-hooks"))
        self.git("config", "user.name", "Synthetic operator")
        self.git("config", "user.email", "test@example.test")
        (self.root / "tracked").write_text("baseline\n")
        self.git("add", "tracked")
        self.git("commit", "-qm", "Baseline")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")

    def git(self, *args):
        return subprocess.check_output(
            ["git", *args], cwd=self.root, text=True, stderr=subprocess.DEVNULL
        ).strip()

    def observe(self, directory=None):
        out = subprocess.check_output(
            [sys.executable, str(CHECKER.with_name("handoff_state.py")), self.bead],
            cwd=directory or self.root,
            text=True,
        )
        self.assertNotIn(str(self.root), out)
        self.assertNotIn("sensitive-name", out)
        return json.loads(out)

    def test_dirty_index_working_content_and_untracked_paths_stay_separate(self):
        initial = self.observe()
        self.assertTrue(initial["branch_names_bead"])
        self.assertEqual(initial["cached_origin_main"], initial["head"])
        self.assertEqual(
            (initial["staged"], initial["unstaged"], initial["ordinary_untracked"]),
            (0, 0, 0),
        )
        (self.root / "tracked").write_text("staged\n")
        self.git("add", "tracked")
        (self.root / "tracked").write_text("unstaged A\n")
        (self.root / "sensitive-name\nwith\ttab").write_text("uncaptured B\n")
        index = self.root / ".git/index"
        index_before = (index.stat().st_mtime_ns, index.read_bytes())
        dirty = self.observe()
        self.assertEqual(
            (dirty["staged"], dirty["unstaged"], dirty["ordinary_untracked"]), (1, 1, 1)
        )
        self.assertNotEqual(
            initial["index_entries_sha256"], dirty["index_entries_sha256"]
        )
        (self.root / "tracked").write_text("unstaged C\n")
        self.assertEqual(
            dirty, self.observe()
        )  # An index identity cannot certify working bytes.
        self.assertEqual((index.stat().st_mtime_ns, index.read_bytes()), index_before)
        self.assertEqual(
            (self.root / "sensitive-name\nwith\ttab").read_text(), "uncaptured B\n"
        )

    def test_detached_locked_worktree_and_missing_base_remain_visible(self):
        self.git("update-ref", "-d", "refs/remotes/origin/main")
        self.git("worktree", "add", "-q", "--detach", "linked", "HEAD")
        self.git("worktree", "lock", "--reason", "sensitive-name", "linked")
        self.git("init", "-q", "unregistered")
        self.git(
            "-C",
            "unregistered",
            "-c",
            "user.name=Fixture",
            "-c",
            "user.email=nested@example.test",
            "-c",
            "core.hooksPath=/dev/null",
            "commit",
            "--allow-empty",
            "-qm",
            "Unrelated repository",
        )
        outer = self.observe()
        self.assertEqual(
            (
                outer["ordinary_untracked"],
                outer["untracked_registered_worktrees"],
                outer["untracked_opaque_directories"],
            ),
            (0, 1, 1),
        )
        sub = self.root / "empty-directory"
        sub.mkdir()
        self.assertEqual(self.observe(sub), outer)
        self.git("-C", "linked", "update-index", "--assume-unchanged", "tracked")
        state = self.observe(self.root / "linked")
        self.assertEqual(
            (
                state["attached"],
                state["branch_names_bead"],
                state["linked_worktree"],
                state["locked"],
            ),
            (False, False, True, True),
        )
        self.assertIsNone(state["cached_origin_main"])
        self.assertEqual(state["limited_index_entries"], 1)
        self.assertIn("locked", self.git("worktree", "list", "--porcelain"))


class IntegrationSlotChecks(unittest.TestCase):
    def test_last_slot_and_two_migration_branches_against_real_git_objects(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            git_path = shutil.which("git")

            def git(*args):
                return subprocess.check_output(
                    [git_path, *args], cwd=root, text=True, stderr=subprocess.DEVNULL
                ).strip()

            def migration(app, name):
                path = root / app / "migrations" / (name + ".py")
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("# Synthetic migration slot\n")
                git("add", "--", str(path))

            git("init", "-q")
            git("config", "user.name", "Slot fixture")
            git("config", "user.email", "slot@example.test")
            git("config", "core.hooksPath", str(root / "empty-hooks"))
            repo = "intent-solutions-io/catalyst-onboarding-v2"
            git("remote", "add", "origin", "https://github.com/" + repo)
            for app, name in [
                ("correspondence", "0029_agent_reply"),
                ("other", "0001_existing_a"),
                ("other", "0001_existing_b"),
            ]:
                migration(app, name)
            git("commit", "-qm", "Accepted historical baseline")
            base = git("rev-parse", "HEAD")
            bead = "catalyst-v2-example.2"
            branch = "fix/" + bead + "-address"
            git("switch", "-qc", branch)
            migration("correspondence", "0029_address_change")
            migration("different", "0029_unrelated")
            git("commit", "-qm", "Simulate the observed collision")
            head = git("rev-parse", "HEAD")
            data = root / "pages.jsonl"
            gh = root / "gh"
            gh.write_text(
                f"#!{sys.executable}\nimport sys\nfrom pathlib import Path\nif sys.argv[1:4]==['pr','view','11']:\n print(Path('body.json').read_text())\nelse:\n assert sys.argv[1:4]==['api','--paginate','repos/{repo}/pulls?state=open&per_page=100'];print(Path({str(data)!r}).read_text(),end='')\n"
            )
            gh.chmod(0o755)
            git_wrapper = root / "git"
            git_wrapper.write_text(
                f"#!{sys.executable}\nfrom pathlib import Path\nimport os,sys\nif 'ls-remote' in sys.argv:\n assert sys.argv[-3:]==['ls-remote','origin','refs/heads/main']; print(Path('live-base').read_text()+'\\trefs/heads/main')\nelse:\n os.execv({git_path!r},[{git_path!r},*sys.argv[1:]])\n"
            )
            git_wrapper.chmod(0o755)
            (root / "live-base").write_text(base)
            row = dict(
                number=11,
                state="open",
                base="main",
                base_sha=base,
                branch=branch,
                head=head,
                source=repo,
                target=repo,
            )

            def check(pages):
                data.write_text("".join(json.dumps(page) + "\n" for page in pages))
                return subprocess.run(
                    [
                        sys.executable,
                        str(CHECKER.with_name("check_integration_slot.py")),
                        "--pr",
                        "11",
                        "--bead",
                        bead,
                        "--base",
                        base,
                        "--candidate",
                        head,
                    ],
                    cwd=root,
                    env={
                        **os.environ,
                        "PATH": str(root) + os.pathsep + os.environ["PATH"],
                    },
                    text=True,
                    capture_output=True,
                )

            inspection = subprocess.check_output(
                [
                    sys.executable,
                    str(CHECKER.with_name("check_integration_slot.py")),
                    "--migration-review-only",
                    "--base",
                    base,
                    "--candidate",
                    head,
                ],
                cwd=root,
                text=True,
            )
            self.assertIn("0029_agent_reply", inspection)
            self.assertIn("integration slot and graph validity unverified", inspection)
            # The two leaves have no scoped disposition. The ordinary route must stop.
            body_file = root / "body.json"
            body_file.write_text(json.dumps({"body": "No migration disposition"}))
            self.assertEqual(check([[row]]).returncode, 1)
            migration("correspondence", "0030_merge")
            merge_path = root / "correspondence/migrations/0030_merge.py"
            merge_path.write_text(
                "from django.db import migrations\nclass Migration(migrations.Migration):\n    dependencies = [('correspondence','0029_address_change'),('correspondence','0029_agent_reply')]\n    operations = []\n"
            )
            report = "000-docs/000-aars/124-AA-AACR-fixture.md"
            marker = "[group: correspondence/migrations/0029_address_change.py, correspondence/migrations/0029_agent_reply.py]"
            field = f"Migration: Deliberate join of both leaves. {marker} [Django graph PASS: receipt:fixture-graph] [PostgreSQL PASS: receipt:fixture-db]"
            path = root / report
            path.parent.mkdir(parents=True)
            path.write_text("# Synthetic report\n\n## PR handoff\n\n" + field + "\n")
            git("add", "--", report, str(merge_path))
            git("commit", "-qm", "Record synthetic reviewed migration disposition")
            head = git("rev-parse", "HEAD")
            row["head"] = head
            link = f"[Candidate report 124](https://github.com/{repo}/blob/{head}/{report})"
            for bad in [
                field.replace("0029_address_change", "unrelated"),
                field.replace("[PostgreSQL PASS: receipt:fixture-db]", ""),
                field.replace("Django graph PASS", "Django graph pending"),
            ]:
                with self.subTest(bad=bad):
                    body_file.write_text(json.dumps({"body": link + "\n" + bad}))
                    self.assertEqual(check([[row]]).returncode, 1)
            # Both records can agree and still omit the actual sibling or positive DB evidence.
            for bad in (
                field.replace("0029_address_change", "unrelated"),
                field.replace("[PostgreSQL PASS: receipt:fixture-db]", ""),
            ):
                with self.subTest(committed=bad):
                    path.write_text(
                        "# Synthetic report\n\n## PR handoff\n\n" + bad + "\n"
                    )
                    git("add", report)
                    git("commit", "-qm", "Synthetic insufficient migration disposition")
                    head = git("rev-parse", "HEAD")
                    row["head"] = head
                    body_file.write_text(
                        json.dumps(
                            {
                                "body": f"[Candidate report 124](https://github.com/{repo}/blob/{head}/{report})\n"
                                + bad
                            }
                        )
                    )
                    self.assertEqual(check([[row]]).returncode, 1)
            path.write_text("# Synthetic report\n\n## PR handoff\n\n" + field + "\n")
            git("add", report)
            git("commit", "-qm", "Restore fully scoped positive disposition")
            head = git("rev-parse", "HEAD")
            row["head"] = head
            link = f"[Candidate report 124](https://github.com/{repo}/blob/{head}/{report})"
            body_file.write_text(json.dumps({"body": link + "\n" + field}))
            allowed = check([[row]])
            self.assertEqual(allowed.returncode, 0, allowed.stderr)
            self.assertIn("0029_agent_reply", allowed.stdout)
            self.assertIn("0029_address_change", allowed.stdout)
            self.assertNotIn("0001_existing", allowed.stdout)
            self.assertNotIn("0029_unrelated", allowed.stdout)
            for pages in [
                [],
                [[]],
                [[row], [{**row, "number": 12}]],
                [[{**row, "head": base}]],
                [[{**row, "source": "outside/fork"}]],
                [[{**row, "base": "other"}]],
                [[{**row, "branch": "fix/catalyst-v2-other-work"}]],
            ]:
                with self.subTest(pages=pages):
                    self.assertEqual(check(pages).returncode, 1)
            (root / "live-base").write_text(head)
            self.assertEqual(check([[row]]).returncode, 1)
            (root / "live-base").write_text(base)
            git("switch", "-q", "--detach", head)
            self.assertEqual(check([[row]]).returncode, 1)


class ShadowInputChecks(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.policy = Path(ci_shadow.__file__).resolve()
        self.index = ci_shadow.INDEX.decode()
        self.register = ci_shadow.REGISTER.decode()
        self.new = "000-docs/000-aars/125-AA-AACR-g11.md"
        self.old = "000-docs/000-aars/124-AA-AACR-g10.md"
        self.git("init", "-q")
        self.git("config", "core.hooksPath", ".git/hooks")
        self.git("config", "user.name", "Synthetic shadow observer")
        self.git("config", "user.email", "checks@example.test")
        for path in (self.index, self.register, self.old):
            self.write(path, "Prior " + path)
        self.write(ci_shadow.POLICY, self.policy.read_text())
        self.base = self.commit()
        for path in (self.index, self.register, self.new):
            self.write(path, "Changed " + path)
        self.head = self.commit()

    def git(self, *args):
        return subprocess.check_output(
            ["git", *args], cwd=self.root, stderr=subprocess.DEVNULL, text=True
        ).strip()

    def write(self, path, value):
        dest = self.root / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(value)

    def commit(self):
        self.git("add", "-A")
        self.git("commit", "-qm", "Synthetic immutable inputs")
        return self.git("rev-parse", "HEAD")

    def observe(self, base, head):
        run = subprocess.run(
            [
                sys.executable,
                "-I",
                "-B",
                str(self.policy),
                "--replay",
                "--base",
                base,
                "--candidate",
                head,
            ],
            cwd=self.root,
            text=True,
            capture_output=True,
        )
        result = json.loads(run.stdout)
        self.assertFalse(result["reuse_authorized"])
        self.assertTrue(result["new_main_attestation_required"])
        self.assertEqual(result["existing_checks"], "all_required")
        return run.returncode, result

    def test_narrative_replay_uses_immutable_git_and_never_waives_fresh_evidence(self):
        self.write(self.new, "uncommitted material")
        code, result = self.observe(self.base, self.head)
        self.assertEqual(code, 0)
        self.assertEqual(result["input_shape"], "new_narrative_report")
        self.assertEqual(result["changed_paths"], 3)
        self.assertEqual(result["observation"], "offline_replay")
        self.assertEqual(
            result["candidate_tree"], self.git("rev-parse", self.head + "^{tree}")
        )
        for start, end in [
            (self.head, self.base),
            (self.base, "HEAD"),
            ("0" * 40, self.head),
            (self.head, self.head),
        ]:
            with self.subTest(start=start, end=end):
                code, result = self.observe(start, end)
                self.assertEqual(code, 1)
                self.assertEqual(result["input_shape"], "full_or_unknown")

    def test_code_policy_dependencies_migrations_security_fixtures_and_unknown_paths_take_full_lane(
        self,
    ):
        for path, group in [
            ("applications/models.py", "application"),
            (".github/workflows/ci.yml", "governance_or_checks"),
            (ci_shadow.POLICY, "governance_or_checks"),
            (
                "000-docs/009-DR-STND-developer-workflow-and-quality-contract.md",
                "governance_or_checks",
            ),
            ("requirements/base.txt", "dependencies_or_toolchain"),
            ("applications/migrations/0099_test.py", "migration"),
            ("deploy/production/profile.yaml", "deployment_or_image"),
            ("correspondence/proofs.py", "security_or_privacy"),
            ("tests/conftest.py", "tests_or_fixtures"),
            ("workflow/effects.py", "external_effects"),
            ("unclassified.thing", "unknown"),
        ]:
            with self.subTest(path=path):
                self.git("switch", "-q", "--detach", self.head)
                self.write(path, "new content")
                code, result = self.observe(self.base, self.commit())
                self.assertEqual(code, 0)
                self.assertIn(group, result["categories"])
                self.assertEqual(result["input_shape"], "full_or_unknown")

    def test_narrative_lookalikes_moves_modes_copies_or_reused_numbers_are_conservative(
        self,
    ):
        for change in (
            "rename",
            "executable",
            "symlink",
            "delete",
            "copy",
            "reuse_number",
            "two",
            "missing_index",
        ):
            with self.subTest(change=change):
                self.git("switch", "-q", "--detach", self.head)
                new = self.root / self.new
                if change == "rename":
                    (self.root / self.old).replace(new)
                elif change == "executable":
                    new.chmod(0o755)
                elif change == "symlink":
                    new.unlink()
                    new.symlink_to("elsewhere")
                elif change == "delete":
                    new.unlink()
                elif change == "copy":
                    new.write_bytes((self.root / self.old).read_bytes())
                elif change == "reuse_number":
                    new.rename(new.with_name("124-AA-AACR-new.md"))
                elif change == "two":
                    self.write("000-docs/000-aars/126-AA-AACR-extra.md", "additional")
                else:
                    self.git("restore", "--source", self.base, "--", self.index)
                code, result = self.observe(self.base, self.commit())
                self.assertEqual(code, 0)
                self.assertEqual(result["input_shape"], "full_or_unknown")

    def test_live_contract_requires_protected_source_and_stable_host_coordinates(self):
        repo = {"full_name": ci_shadow.REPO}
        row = {
            "number": 7,
            "state": "open",
            "base": {"ref": "main", "repo": repo, "sha": self.base},
            "head": {"repo": repo, "sha": self.head},
        }
        virtual = "1" * 40

        def ref(sha):
            return {"object": {"sha": sha}}

        test = {
            "sha": virtual,
            "parents": [{"sha": self.base}, {"sha": self.head}],
            "tree": {"sha": self.git("rev-parse", self.head + "^{tree}")},
        }
        base_ep, head_ep, merge_ep = (
            "git/ref/heads/main",
            "git/ref/pull/7/head",
            "git/ref/pull/7/merge",
        )
        data = {
            base_ep: ref(self.base),
            "pulls/7": row,
            head_ep: ref(self.head),
            merge_ep: ref(virtual),
            "git/commits/" + virtual: test,
        }
        other = self.root / "untrusted.py"
        other.write_text("Different classifier")
        with (
            chdir(self.root),
            patch.object(ci_shadow, "api", side_effect=data.__getitem__),
        ):
            self.assertEqual(
                ci_shadow.verify_live(self.policy, 7, self.base, self.head), virtual
            )
            with self.assertRaises(ValueError):
                ci_shadow.verify_live(other, 7, self.base, self.head)
        for key, invalid in [
            (base_ep, ref(self.head)),
            ("pulls/7", {**row, "state": "closed"}),
            (
                "pulls/7",
                {
                    **row,
                    "head": {
                        "repo": {"full_name": "separate/repository"},
                        "sha": self.head,
                    },
                },
            ),
            (head_ep, ref(self.base)),
            (
                "git/commits/" + virtual,
                {**test, "parents": [{"sha": self.head}, {"sha": self.base}]},
            ),
            ("git/commits/" + virtual, {**test, "tree": {"sha": self.base}}),
        ]:
            with (
                self.subTest(key=key),
                chdir(self.root),
                patch.object(
                    ci_shadow, "api", side_effect={**data, key: invalid}.__getitem__
                ),
                self.assertRaises(ValueError),
            ):
                ci_shadow.verify_live(self.policy, 7, self.base, self.head)


if __name__ == "__main__":
    unittest.main()
