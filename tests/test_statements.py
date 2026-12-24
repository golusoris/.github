"""Statements in the health files that must agree with the files they describe.

Each statement was wrong once in review. A licence badge and a checkpoint job
are parsed and compared with REUSE.toml and the checkpoint policy. Prose cannot
be judged by a pattern: the paragraphs that state the signing, title and review
rules are pinned word for word in RULE_PARAGRAPHS, so a changed or added rule
fails until the same pull request changes the pinned text too. The signing and
review rules are also compared with the ruleset.
"""

import json
import re
import shlex
import tomllib
import unittest

import yaml

from .repo_checks import ROOT

LINKED_IMAGE = re.compile(r"\[!\[([^\]]*)\]\(([^)]*)\)\]\(([^)]*)\)")
HTML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
BADGE_PATH = "https://img.shields.io/badge/"
# The page each badge must open; both name every licence, a licence text does not.
LICENCE_PAGES = {
    "README.md": "REUSE.toml",
    "profile/README.md": "https://github.com/golusoris/.github/blob/main/profile/README.md#upstream-and-licence",
}

RULE_WORDS = re.compile(
    r"\bsign(?:s|ed|ing|atures?|-off)?\b|\btrailers?\b|git commit|\bconventional commits?\b|\bresolv|\bthreads?\b|\bcomments?\b",
    re.IGNORECASE,
)
RULE_PARAGRAPHS = {
    "CONTRIBUTING.md": [
        "golusoris has a single maintainer. Pull requests merge once the required checks pass and need no approving"
        " review; the `praetor-main-protection` ruleset requires zero approvals, signed commits and linear history."
        " This holds until a second maintainer joins.",
        "Review bots, such as CodeRabbit, Sourcery and Codacy, comment on pull requests. Each comment is fixed or"
        " answered, and each review thread is resolved, before the pull request merges: the ruleset blocks merging"
        " while a review thread is unresolved. A top-level comment, such as a bot's walkthrough, has no thread to"
        " resolve. No bot review counts as an approval.",
        "Commits are signed and carry a `Signed-off-by` trailer (`git commit -s -S`). Pull request titles follow"
        " [Conventional Commits](https://www.conventionalcommits.org/).",
    ],
    "profile/README.md": [
        "Start with [CONTRIBUTING.md](https://github.com/golusoris/.github/blob/main/CONTRIBUTING.md) for"
        " contribution guidelines, signing expectations, and Conventional Commits conventions. Report"
        " vulnerabilities privately as described in"
        " [SECURITY.md](https://github.com/golusoris/.github/blob/main/SECURITY.md).",
        "The `golusoris/.github` repository declares the 21 invariants of the High-Integrity Systems Standard"
        " (HISS) from [Praetor](https://github.com/cordanaLLM/praetor) in"
        " [`AGENTS.md`](https://github.com/golusoris/.github/blob/main/AGENTS.md). Its table names the check that"
        " enforces each invariant and marks the invariants that are advisory only. Pull request titles follow"
        " Conventional Commits. Every commit carries a cryptographic signature (`git commit -S`) and, separately,"
        " a `Signed-off-by` trailer (`git commit -s`), as"
        " [`CONTRIBUTING.md`](https://github.com/golusoris/.github/blob/main/CONTRIBUTING.md) describes.",
    ],
}

CHECKPOINT_SCRIPT = ".config/lefthook/scripts/checkpoint.py"
CHECKPOINT_COMMAND = ["sh", ".config/lefthook/python.sh", "-B", CHECKPOINT_SCRIPT]


def read(name):
    """Return the text of a repository file."""
    return (ROOT / name).read_text(encoding="utf-8")


def licences_of(reuse):
    """Return the licence identifiers that a REUSE.toml text assigns."""
    return {table["SPDX-License-Identifier"] for table in tomllib.loads(reuse)["annotations"]}


def badge_licences(address):
    """Return the licences a static shields.io badge address names."""
    # In a badge path a single hyphen separates the fields and two are a literal one.
    fields = re.split(r"(?<!-)-(?!-)", address.removeprefix(BADGE_PATH).partition("?")[0])
    return {name.replace("--", "-") for name in fields[1].split("_·_")} if len(fields) == 3 else set()


def licence_badge_errors(text, page, licences):
    """Return where the one licence badge disagrees with the licences or its page."""
    badges = [badge for badge in LINKED_IMAGE.findall(text) if badge[0] == "License"]
    if len(badges) != 1 or not licences:
        return [f"{len(badges)} licence badges and {len(licences)} licences found"]
    _, address, target = badges[0]
    errors = []
    if badge_licences(address) != licences:
        errors.append(f"licence badge {address} does not name exactly {sorted(licences)}")
    if target != page:
        errors.append(f"licence badge links {target} instead of {page}")
    return errors


def rule_paragraphs(text):
    """Return the paragraphs with a rule word, without badges, HTML comments and line breaks."""
    prose = LINKED_IMAGE.sub("", HTML_COMMENT.sub("", text))
    paragraphs = (" ".join(paragraph.split()) for paragraph in re.split(r"\n\s*\n", prose))
    return [paragraph for paragraph in paragraphs if RULE_WORDS.search(paragraph)]


def rule_errors(name, text):
    """Return the rule paragraphs of a file that differ from the pinned ones."""
    found, pinned = rule_paragraphs(text), RULE_PARAGRAPHS[name]
    errors = [f"{name}: rule text is not pinned; if it is right, update RULE_PARAGRAPHS: {entry}" for entry in found if entry not in pinned]
    errors += [f"{name}: pinned rule text is missing: {entry}" for entry in pinned if entry not in found]
    return errors


def ruleset_errors(ruleset):
    """Return the rules the pinned paragraphs state and the ruleset does not enforce."""
    rules = {rule["type"]: rule.get("parameters", {}) for rule in ruleset["rules"]}
    review = rules.get("pull_request", {})
    stated = {
        "active enforcement": ruleset["enforcement"] == "active",
        "signed commits": "required_signatures" in rules,
        "linear history": "required_linear_history" in rules,
        "resolved review threads": review.get("required_review_thread_resolution") is True,
        "zero approvals": review.get("required_approving_review_count") == 0,
    }
    return [f"ruleset does not enforce {rule}" for rule, holds in stated.items() if not holds]


def hook_jobs(hook):
    """Return the jobs of a lefthook hook in either syntax; none if the hook is conditional."""
    if set(hook) - {"commands", "jobs"}:
        return []
    return [*(hook.get("commands") or {}).values(), *(hook.get("jobs") or [])]


def runs_checkpoint(job, event):
    """Return whether an unconditional job runs the checkpoint script for the event."""
    if set(job) - {"name", "run"}:
        return False
    words = shlex.split(job.get("run", "").replace("--event=", "--event "))
    size = len(CHECKPOINT_COMMAND)
    options = [word for word in words[size:] if word not in ("--json", "--marker")]
    return words[:size] == CHECKPOINT_COMMAND and options == ["--event", event]


def checkpoint_errors(hooks, policy):
    """Return the checkpoint events the policy enables and lefthook does not run."""
    if not policy["enabled"]:
        return []
    events = ("tool", "stop") if policy["on_stop"] else ("tool",)
    return [
        f"lefthook.yml does not run the {event} checkpoint"
        for event in events
        if not any(runs_checkpoint(job, event) for job in hook_jobs(hooks.get(f"agent-checkpoint-{event}") or {}))
    ]


class RepositoryTest(unittest.TestCase):
    """The committed files agree with each other."""

    def test_licence_badges(self):
        """Both badges name the licences of REUSE.toml and open the right page."""
        for name, page in LICENCE_PAGES.items():
            with self.subTest(name=name):
                self.assertEqual(licence_badge_errors(read(name), page, licences_of(read("REUSE.toml"))), [])

    def test_rule_paragraphs(self):
        """The rule paragraphs are the pinned ones."""
        for name in RULE_PARAGRAPHS:
            with self.subTest(name=name):
                self.assertEqual(rule_errors(name, read(name)), [])

    def test_ruleset(self):
        """The ruleset enforces what the pinned paragraphs state."""
        self.assertEqual(ruleset_errors(json.loads(read(".github/rulesets/main.json"))), [])

    def test_checkpoint_jobs(self):
        """The hook file runs the checkpoints of the policy, with a script that exists."""
        policy = json.loads(read(".config/agent/checkpoint.json"))
        self.assertEqual(checkpoint_errors(yaml.safe_load(read("lefthook.yml")), policy), [])
        self.assertTrue((ROOT / CHECKPOINT_SCRIPT).is_file())


class PlantedFaultTest(unittest.TestCase):
    """Each fault is planted in a correct text and must be refused."""

    BADGE = "[![License](https://img.shields.io/badge/License-EUPL--1.2_·_CC--BY--SA--4.0-3b82f6?style=flat)](REUSE.toml)"
    JOB = f"sh .config/lefthook/python.sh -B {CHECKPOINT_SCRIPT} --event stop --json --marker"

    def assertRefused(self, check, text, faults):
        """Assert the text passes and each (old, new) replacement applies and is refused."""
        self.assertEqual(check(text), [])
        for old, new in faults:
            with self.subTest(old=old, new=new):
                self.assertIn(old, text)
                self.assertNotEqual(check(text.replace(old, new)), [])

    def assertRuleRefused(self, name, faults):
        """Assert each fault in the pinned text of a file is refused."""
        text = "\n\n".join([*RULE_PARAGRAPHS[name], "## End"])
        self.assertRefused(lambda changed: rule_errors(name, changed), text, faults)

    def test_licence_badge(self):
        """One licence too few or too many, a near name, one licence text, no badge or two."""
        self.assertRefused(
            lambda text: licence_badge_errors(text, "REUSE.toml", {"EUPL-1.2", "CC-BY-SA-4.0"}),
            self.BADGE,
            [
                ("_·_CC--BY--SA--4.0", ""),
                ("4.0-3b", "4.0_·_MIT-3b"),
                ("EUPL--1.2", "EUPL--1.20"),
                ("](REUSE.toml)", "](LICENSE)"),
                (self.BADGE, ""),
                (self.BADGE, self.BADGE * 2),
            ],
        )

    def test_contributing_rules(self):
        """The faults review found, and rules added beside the right ones."""
        self.assertRuleRefused(
            "CONTRIBUTING.md",
            [
                ("signed and carry a", "signed with a"),
                ("commit -s -S", "commit -s"),
                ("Pull request titles follow", "Commits follow"),
                ("each review thread is resolved", "every bot comment is resolved"),
                ("requires zero approvals", "requires one approval"),
                ("## End", "Comments are all resolved before merge."),
                ("## End", "Every commit message must use Conventional Commits."),
            ],
        )

    def test_profile_rules(self):
        """A missing or swapped signing option, a wrong title rule and an added rule."""
        self.assertRuleRefused(
            "profile/README.md",
            [
                (" (`git commit -S`)", ""),
                ("signature (`git commit -S`)", "signature (`git commit -s`)"),
                ("Pull request titles follow", "Commits follow"),
                ("## End", "The trailer counts as the signature."),
            ],
        )

    def test_line_breaks_are_free(self):
        """The same words on other lines pass."""
        name = "CONTRIBUTING.md"
        self.assertEqual(rule_errors(name, "\n\n".join(RULE_PARAGRAPHS[name]).replace(". ", ".\n")), [])

    def test_ruleset(self):
        """A ruleset without one stated rule is refused."""
        self.assertRefused(
            lambda text: ruleset_errors(json.loads(text)),
            json.dumps(json.loads(read(".github/rulesets/main.json"))),
            [
                ('"enforcement": "active"', '"enforcement": "evaluate"'),
                ("required_signatures", "creation"),
                ("required_linear_history", "creation"),
                ('"required_review_thread_resolution": true', '"required_review_thread_resolution": false'),
                ('"required_approving_review_count": 0', '"required_approving_review_count": 1'),
            ],
        )

    def check_stop_job(self, text):
        """Check a hook file that holds only the stop job next to a right tool job."""
        tool = {"jobs": [{"run": self.JOB.replace("stop", "tool")}]}
        return checkpoint_errors({**yaml.safe_load(text), "agent-checkpoint-tool": tool}, {"enabled": True, "on_stop": True})

    def test_checkpoint_job(self):
        """A missing, renamed, conditional or merely printed checkpoint job is refused."""
        self.assertRefused(
            self.check_stop_job,
            f"agent-checkpoint-stop:\n  commands:\n    checkpoint:\n      run: {self.JOB}\n",
            [
                ("agent-checkpoint-stop:", "agent-other:"),
                ("--event stop", "--event tool"),
                ("--event stop", "--event stopx"),
                ("run: sh", "run: echo sh"),
                ("--marker", "--marker || true"),
                ("      run:", "      skip: true\n      run:"),
                ("  commands:", "  skip: true\n  commands:"),
            ],
        )

    def test_equal_checkpoint_forms_pass(self):
        """The jobs syntax and --event=stop are the same job; a disabled event needs none."""
        job = {"name": "checkpoint", "run": self.JOB.replace("--event stop", "--event=stop")}
        self.assertTrue(runs_checkpoint(job, "stop"))
        self.assertEqual(hook_jobs({"jobs": [job]}), [job])
        tool = {"agent-checkpoint-tool": {"jobs": [{"run": self.JOB.replace("stop", "tool")}]}}
        self.assertEqual(checkpoint_errors(tool, {"enabled": True, "on_stop": False}), [])
        self.assertEqual(checkpoint_errors({}, {"enabled": False, "on_stop": True}), [])


if __name__ == "__main__":
    unittest.main()
