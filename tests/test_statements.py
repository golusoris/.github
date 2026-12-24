"""Statements in the health files that must agree with the files they describe.

Each statement was wrong once in review. A licence badge and a checkpoint job
are parsed and compared with REUSE.toml and the checkpoint policy; a job must be
exactly the one the engine writes. Prose cannot be judged by a pattern, so the
rules are pinned word for word in PINNED: all of CONTRIBUTING.md, and all of the
profile sections in RULE_SECTIONS. A changed rule fails until the same pull
request changes the pinned text too. The review rules are also compared with the
ruleset. A rule written in another profile section is not noticed.
"""

import json
import re
import unittest
from itertools import zip_longest

import yaml

from .repo_checks import ROOT

LINKED_IMAGE = re.compile(r"\[!\[([^\]]*)\]\(([^)]*)\)\]\(([^)]*)\)")
IMAGE = re.compile(r"!\[[^\]]*\](?:\([^)]*\)|\[[^\]]*\])|<img\b[^>]*>")
HTML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
LICENCE_WORD = re.compile(r"licen[cs]e", re.IGNORECASE)
LICENCE_FIELD = re.compile(r"""^\s*SPDX-License-Identifier\s*=\s*(\[[^\]]*\]|"[^"]+"|'[^']+')""", re.MULTILINE)
LICENCE_KEY = re.compile(r"^[^#\n]*SPDX-License-Identifier", re.MULTILINE)
QUOTED = re.compile(r"""["']([^"']+)["']""")
OPERATOR = re.compile(r"\s+(?:AND|OR|WITH)\s+|[()]")
BADGE_PATH = "https://img.shields.io/badge/"
# The page each badge must open; both name every licence, a licence text does not.
LICENCE_PAGES = {
    "README.md": "REUSE.toml",
    "profile/README.md": "https://github.com/golusoris/.github/blob/main/profile/README.md#upstream-and-licence",
}

# The profile sections that state contribution rules.
RULE_SECTIONS = ("Contribute", "Standards & Governance")
PINNED = {
    "CONTRIBUTING.md": [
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
    ],
    "profile/README.md": [
        "## Contribute",
        "Start with [CONTRIBUTING.md](https://github.com/golusoris/.github/blob/main/CONTRIBUTING.md) for"
        " contribution guidelines, signing expectations, and Conventional Commits conventions. Report"
        " vulnerabilities privately as described in"
        " [SECURITY.md](https://github.com/golusoris/.github/blob/main/SECURITY.md).",
        "## Standards & Governance",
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
CHECKPOINT_COMMAND = f"sh .config/lefthook/python.sh -B {CHECKPOINT_SCRIPT} --event {{}} --json --marker"
# Top-level lefthook.yml keys that no hook depends on. One that is neither listed here nor
# a hook, such as extends, may change a hook from elsewhere.
LEFTHOOK_SETTINGS = {"assert_lefthook_installed", "colors", "min_version", "output"}
HOOK_CONTENT = {"commands", "jobs", "scripts"}


def read(name):
    """Return the text of a repository file."""
    return (ROOT / name).read_text(encoding="utf-8")


def licences_of(reuse):
    """Return the licence identifiers that a REUSE.toml text assigns, none if one is in a form not read."""
    fields = LICENCE_FIELD.findall(reuse)
    if len(fields) != len(LICENCE_KEY.findall(reuse)):
        return set()
    names = (name for field in fields for name in QUOTED.findall(field))
    return {part for name in names for part in OPERATOR.split(name) if part}


def badge_licences(address):
    """Return the licences a static shields.io badge address names."""
    # In a badge path a single hyphen separates the fields and two are a literal one.
    fields = re.split(r"(?<!-)-(?!-)", address.removeprefix(BADGE_PATH).partition("?")[0])
    return {name.replace("--", "-") for name in fields[1].split("_·_")} if len(fields) == 3 else set()


def licence_badge_errors(text, page, licences):
    """Return where the one licence badge disagrees with the licences or its page."""
    shown = HTML_COMMENT.sub("", text)
    images = [image for image in IMAGE.findall(shown) if LICENCE_WORD.search(image)]
    badges = [badge for badge in LINKED_IMAGE.findall(shown) if LICENCE_WORD.search(badge[0] + badge[1])]
    if len(images) != 1 or len(badges) != 1 or not licences:
        return [f"{len(images)} licence images, {len(badges)} linked, and {len(licences)} licences found"]
    _, address, target = badges[0]
    errors = []
    if not address.startswith(BADGE_PATH) or badge_licences(address) != licences:
        errors.append(f"licence badge {address} does not name exactly {sorted(licences)}")
    if target != page:
        errors.append(f"licence badge links {target} instead of {page}")
    return errors


def rule_paragraphs(name, text):
    """Return the paragraphs that state rules, without HTML comments and line breaks."""
    sections = re.split(r"^(?=## )", HTML_COMMENT.sub("", text), flags=re.MULTILINE)
    if name != "CONTRIBUTING.md":
        sections = [section for section in sections if section.partition("\n")[0].removeprefix("## ").strip() in RULE_SECTIONS]
    paragraphs = re.split(r"\n\s*\n", "\n\n".join(sections))
    return [" ".join(paragraph.split()) for paragraph in paragraphs if paragraph.strip()]


def rule_errors(name, text):
    """Return where the rule paragraphs of a file, in order, differ from the pinned ones."""
    pairs = zip_longest(rule_paragraphs(name, text), PINNED[name])
    return [f"{name}: if this text is right, update PINNED: {found!r}, pinned: {pinned!r}" for found, pinned in pairs if found != pinned]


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


def checkpoint_errors(hooks, policy):
    """Return the checkpoint events the policy enables and lefthook does not run."""
    if not policy["enabled"]:
        return []
    others = [key for key, value in hooks.items() if key not in LEFTHOOK_SETTINGS and not (isinstance(value, dict) and HOOK_CONTENT & set(value))]
    errors = [f"lefthook.yml: {key} may change the hooks from elsewhere; if it cannot, add it to LEFTHOOK_SETTINGS" for key in others]
    for event in ("tool", "stop") if policy["on_stop"] else ("tool",):
        hook = f"agent-checkpoint-{event}"
        expected = {"commands": {"checkpoint": {"run": CHECKPOINT_COMMAND.format(event)}}}
        if hooks.get(hook) != expected:
            errors.append(f"lefthook.yml: {hook} is {hooks.get(hook)} instead of {expected}")
    return errors


class RepositoryTest(unittest.TestCase):
    """The committed files agree with each other."""

    def test_licence_badges(self):
        """Both badges name the licences of REUSE.toml and open the right page."""
        for name, page in LICENCE_PAGES.items():
            with self.subTest(name=name):
                self.assertEqual(licence_badge_errors(read(name), page, licences_of(read("REUSE.toml"))), [])

    def test_rule_paragraphs(self):
        """CONTRIBUTING.md and the rule sections of the profile are the pinned ones."""
        for name in PINNED:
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

    def assertRefused(self, check, text, faults):
        """Assert the text passes and each (old, new) replacement applies and is refused."""
        self.assertEqual(check(text), [])
        for old, new in faults:
            with self.subTest(old=old, new=new):
                self.assertIn(old, text)
                self.assertNotEqual(check(text.replace(old, new)), [])

    def assertRuleRefused(self, name, faults):
        """Assert each fault in the pinned text of a file is refused."""
        text = "\n\n".join([*PINNED[name], "<!-- ## End -->"])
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
                ("img.shields.io", "example.org"),
                (self.BADGE, self.BADGE + "\n![License][mit]"),
                (self.BADGE, ""),
                (self.BADGE, self.BADGE.removeprefix("[").removesuffix("](REUSE.toml)")),
                (self.BADGE, self.BADGE * 2),
                (self.BADGE, f"<!-- {self.BADGE} -->"),
                (self.BADGE, self.BADGE + "![Licence](https://img.shields.io/badge/Terms-MIT-blue)"),
                (self.BADGE, self.BADGE + '<img src="https://img.shields.io/badge/License-MIT-blue">'),
                (self.BADGE, self.BADGE + "[![Licence](https://img.shields.io/badge/Terms-MIT-blue)](LICENSE)"),
            ],
        )

    def test_licence_fields(self):
        """A string, an expression and an array are read, a comment is not, any other form gives no licence."""
        for field in ('"A OR B"', '["A", "B"]', "[\n  'A',\n  '(B)',\n]"):
            with self.subTest(field=field):
                self.assertEqual(licences_of(f'# SPDX-License-Identifier = "C"\nSPDX-License-Identifier = {field}\n'), {"A", "B"})
        self.assertEqual(licences_of('SPDX-FileCopyrightText = "A"'), set())
        for line in ('"SPDX-License-Identifier" = "B"', 'SPDX-License-Identifier = """B"""'):
            with self.subTest(line=line):
                self.assertEqual(licences_of(f'SPDX-License-Identifier = "A"\n{line}\n'), set())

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
                ("<!-- ## End -->", "Comments are all resolved before merge."),
                ("<!-- ## End -->", "Every commit message must use Conventional Commits."),
                ("<!-- ## End -->", "Any other sentence."),
                ("## Commits", "## Obsolete"),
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
                ("<!-- ## End -->", "The trailer counts as the signature."),
                ("<!-- ## End -->", "Pull request titles may take any form."),
                ("<!-- ## End -->", "Every pull request must be reviewed by two maintainers."),
                ("<!-- ## End -->", "Any other sentence."),
                ("<!-- ## End -->", "## Contribute\n\nAsk first."),
                ("## Contribute", "## Other"),
            ],
        )

    def test_other_profile_sections_are_free(self):
        """A profile section that states no rules can change."""
        name = "profile/README.md"
        self.assertEqual(rule_errors(name, "Intro.\n\n## Apps\n\nText.\n\n" + "\n\n".join(PINNED[name]) + "\n\n## Support\n\nText.\n"), [])

    def test_line_breaks_are_free(self):
        """The same words on other lines pass."""
        name = "CONTRIBUTING.md"
        self.assertEqual(rule_errors(name, "\n\n".join(PINNED[name]).replace(". ", ".\n")), [])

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

    def test_checkpoint_job(self):
        """A missing, renamed, conditional, changed or merely printed checkpoint job is refused."""
        policy = {"enabled": True, "on_stop": True}
        self.assertRefused(
            lambda text: checkpoint_errors(yaml.safe_load(text), policy),
            "".join(f"agent-checkpoint-{event}:\n  commands:\n    checkpoint:\n      run: {CHECKPOINT_COMMAND.format(event)}\n" for event in ("tool", "stop")),
            [
                ("agent-checkpoint-stop:", "agent-other:"),
                ("agent-checkpoint-tool:", "extends: [extra.yml]\nagent-checkpoint-tool:"),
                ("--event stop", "--event tool"),
                ("--event stop --json", "--event --json stop"),
                ("--event stop --json --marker", '--event stop "--json --marker"'),
                ("--event tool", '"--event tool"'),
                ("run: sh", "run: echo sh"),
                ("--marker", "--marker || true"),
                ("      run:", "      skip: true\n      run:"),
                ("  commands:", "  skip: true\n  commands:"),
                ("run: sh", "run: >-\n        sh\n          "),
            ],
        )

    def test_unreadable_licences_are_refused(self):
        """A badge that names no licence does not match a REUSE.toml that gives none."""
        self.assertNotEqual(licence_badge_errors("[![License](https://img.shields.io/badge/x)](REUSE.toml)", "REUSE.toml", set()), [])

    def test_harmless_settings_are_accepted(self):
        """A setting that changes no hook and another hook of each kind are accepted."""
        hooks = {"agent-checkpoint-tool": {"commands": {"checkpoint": {"run": CHECKPOINT_COMMAND.format("tool")}}}}
        hooks |= {"min_version": "2.0.0", "output": ["summary"], "colors": False, "assert_lefthook_installed": True}
        hooks |= {"lint": {"jobs": [{"run": "true"}]}, "test": {"commands": {}}, "build": {"scripts": {}}}
        self.assertEqual(checkpoint_errors(hooks, {"enabled": True, "on_stop": False}), [])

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

    def test_disabled_checkpoints_need_no_job(self):
        """An event that the policy switches off needs no job."""
        tool = {"agent-checkpoint-tool": {"commands": {"checkpoint": {"run": CHECKPOINT_COMMAND.format("tool")}}}}
        self.assertEqual(checkpoint_errors(tool, {"enabled": True, "on_stop": False}), [])
        self.assertEqual(checkpoint_errors({}, {"enabled": False, "on_stop": True}), [])


if __name__ == "__main__":
    unittest.main()
