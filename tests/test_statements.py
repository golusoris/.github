"""The contribution rules must stay as reviewed and agree with the ruleset.

Statements in CONTRIBUTING.md were wrong in review. Prose cannot be judged by a
pattern, so all of the file is pinned word for word in PINNED: a changed rule
fails until the same pull request changes the pinned text too. The ruleset must
have the settings behind the review rules.
"""

import json
import re
import unittest
from itertools import zip_longest

from .repo_checks import ROOT

PINNED = [
    "# Contributing",
    "This file covers every golusoris repository that ships no `CONTRIBUTING.md` of its own.",
    "## Review",
    "golusoris has a single maintainer. Pull requests merge once the required checks pass and need no approving"
    " review; the `praetor-main-protection` ruleset requires zero approvals, signed commits and linear history."
    " This holds until a second maintainer joins.",
    "Review bots, such as CodeRabbit, Sourcery and Codacy, comment on pull requests. Each comment is fixed or"
    " answered, and each review thread is resolved, before the pull request merges: the ruleset blocks merging"
    " while a review thread is unresolved. A top-level comment, such as a bot's walkthrough, has no thread to"
    " resolve. No bot review counts as an approval.",
    "## Commits",
    "Commits are signed and carry a `Signed-off-by` trailer (`git commit -s -S`). Pull request titles follow"
    " [Conventional Commits](https://www.conventionalcommits.org/).",
    "## Security issues",
    "Report vulnerabilities as described in [SECURITY.md](SECURITY.md), never in a public issue.",
]


def read(name):
    """Return the text of a repository file."""
    return (ROOT / name).read_text(encoding="utf-8")


def rule_errors(text):
    """Return where the paragraphs of CONTRIBUTING.md, without line breaks, differ from the pinned ones."""
    paragraphs = [" ".join(paragraph.split()) for paragraph in re.split(r"\n\s*\n", text)]
    pairs = zip_longest(paragraphs, PINNED)
    return [f"if this text is right, update PINNED: {found!r}, pinned: {pinned!r}" for found, pinned in pairs if found != pinned]


# Two pull request options that ask for an approval beside the count.
APPROVAL_OPTIONS = ("require_last_push_approval", "require_code_owner_review")


def ruleset_errors(ruleset):
    """Return the review rules of CONTRIBUTING.md that the ruleset does not enforce on main."""
    rules = {rule["type"]: rule.get("parameters", {}) for rule in ruleset["rules"]}
    review = rules.get("pull_request", {})
    branches = ruleset["conditions"]["ref_name"]
    stated = {
        "the stated name": ruleset["name"] == "praetor-main-protection",
        "active enforcement": ruleset["enforcement"] == "active",
        "main, with no branch excluded": (ruleset["target"], branches["exclude"]) == ("branch", [])
        and not {"refs/heads/main", "~DEFAULT_BRANCH", "~ALL"}.isdisjoint(branches["include"]),
        "the check that runs these tests": "make test" in [check["context"] for check in rules.get("required_status_checks", {}).get("required_status_checks", [])],
        "signed commits": "required_signatures" in rules,
        "linear history": "required_linear_history" in rules,
        "resolved review threads": review.get("required_review_thread_resolution") is True,
        "zero approvals": review.get("required_approving_review_count") == 0 and not any(map(review.get, APPROVAL_OPTIONS)),
    }
    return [f"ruleset does not have or enforce {rule}" for rule, holds in stated.items() if not holds]


class RepositoryTest(unittest.TestCase):
    """The committed files agree with each other."""

    def test_rule_paragraphs(self):
        """CONTRIBUTING.md has the pinned paragraphs."""
        self.assertEqual(rule_errors(read("CONTRIBUTING.md")), [])

    def test_ruleset(self):
        """The ruleset enforces what the pinned paragraphs state."""
        self.assertEqual(ruleset_errors(json.loads(read(".github/rulesets/main.json"))), [])


class PlantedFaultTest(unittest.TestCase):
    """Each fault is planted in a correct text and must be refused."""

    def assertRefused(self, check, text, faults):
        """Assert the text passes and each (old, new) replacement applies and is refused."""
        self.assertEqual(check(text), [])
        for old, new in faults:
            with self.subTest(old=old, new=new):
                self.assertIn(old, text)
                self.assertNotEqual(check(text.replace(old, new)), [])

    def test_contributing_rules(self):
        """The faults review found, and rules added beside the right ones."""
        text = "\n\n".join(PINNED)
        self.assertRefused(
            rule_errors,
            text,
            [
                ("signed and carry a", "signed with a"),
                ("commit -s -S", "commit -s"),
                ("Pull request titles follow", "Commits follow"),
                ("each review thread is resolved", "every bot comment is resolved"),
                ("requires zero approvals", "requires one approval"),
                ("## Commits", "## Obsolete"),
            ],
        )
        for addition in ("Comments are all resolved before merge.", "Any other sentence.", "<!-- Any comment. -->"):
            with self.subTest(addition=addition):
                self.assertNotEqual(rule_errors(f"{text}\n\n{addition}\n"), [])

    def test_line_breaks_are_free(self):
        """The same words on other lines pass."""
        self.assertEqual(rule_errors("\n\n".join(PINNED).replace(". ", ".\n")), [])

    def test_ruleset(self):
        """A ruleset without one stated rule is refused."""
        self.assertRefused(
            lambda text: ruleset_errors(json.loads(text)),
            json.dumps(json.loads(read(".github/rulesets/main.json"))),
            [
                ('"enforcement": "active"', '"enforcement": "evaluate"'),
                ('"target": "branch"', '"target": "tag"'),
                ('"exclude": []', '"exclude": ["refs/heads/main"]'),
                ("refs/heads/main", "refs/heads/other"),
                ("praetor-main-protection", "other"),
                ("make test", "other"),
                ('"require_last_push_approval": false', '"require_last_push_approval": true'),
                ('"require_code_owner_review": false', '"require_code_owner_review": true'),
                ('"type": "required_status_checks"', '"type": "creation"'),
                ("required_signatures", "creation"),
                ("required_linear_history", "creation"),
                ('"required_review_thread_resolution": true', '"required_review_thread_resolution": false'),
                ('"required_approving_review_count": 0', '"required_approving_review_count": 1'),
            ],
        )

    def test_equal_rulesets_are_accepted(self):
        """A check bound to an app and each way to name the main branch are accepted."""
        text = read(".github/rulesets/main.json")
        for old, new in (
            ('"context": "make test"', '"context": "make test", "integration_id": 1'),
            ('"refs/heads/main"', '"~DEFAULT_BRANCH"'),
            ('"refs/heads/main"', '"~ALL"'),
        ):
            with self.subTest(new=new):
                self.assertIn(old, text)
                self.assertEqual(ruleset_errors(json.loads(text.replace(old, new))), [])


if __name__ == "__main__":
    unittest.main()
