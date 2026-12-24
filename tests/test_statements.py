"""Statements in the health files that must agree with the files they describe.

Each statement was wrong once in review. The checks read the source of the
fact (REUSE.toml, the ruleset, the checkpoint policy) and refuse a text or a
hook file that disagrees with it.
"""

import json
import re
import unittest

import yaml

from .repo_checks import ROOT

LICENCE_ID = re.compile(r'^SPDX-License-Identifier = "([^"]+)"$', re.MULTILINE)
LICENCE_BADGE = re.compile(r"\[!\[License\]\(https://img\.shields\.io/badge/License-([^?)]+)[^)]*\)\]\(([^)]+)\)")
# The targets that name every licence; a single licence text does not.
LICENCE_TARGETS = ("REUSE.toml", "profile/README.md#upstream-and-licence")
MARKDOWN_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")
SENTENCE_END = re.compile(r"(?<=[.!?])\s+")
TRAILER_IS_SIGNATURE = re.compile(r"sign(?:ed|ature)?\s+(?:with|by|through|via|using)\b[^.]*Signed-off-by", re.IGNORECASE)
COMMENT_RESOLVED = re.compile(r"\b(?:all|each|every)\s+(?:\w+\s+){0,3}comments?\b[^,.;]*\bresolved\b", re.IGNORECASE)
CHECKPOINT_SCRIPT = ".config/lefthook/scripts/checkpoint.py"


def read(name):
    """Return the text of a repository file."""
    return (ROOT / name).read_text(encoding="utf-8")


def sentences(text):
    """Return the sentences of a Markdown text, links reduced to their label."""
    return SENTENCE_END.split(" ".join(MARKDOWN_LINK.sub(r"\1", text).split()))


def licence_badge_errors(text, reuse):
    """Return where the licence badge disagrees with the licences of REUSE.toml."""
    licences = sorted(set(LICENCE_ID.findall(reuse)))
    badge = LICENCE_BADGE.search(text)
    if not licences or badge is None:
        return ["licence badge or licence annotation is missing"]
    # shields.io writes a hyphen in a badge message as two hyphens.
    message = badge.group(1).replace("--", "-")
    errors = [f"licence badge does not name {licence}" for licence in licences if licence not in message]
    if not badge.group(2).endswith(LICENCE_TARGETS):
        errors.append(f"licence badge links {badge.group(2)}, which does not name every licence")
    return errors


def signature_errors(text):
    """Return the sentences that do not keep signature and trailer apart."""
    found = [sentence for sentence in sentences(text) if "Signed-off-by" in sentence]
    if not found:
        return ["no sentence states the Signed-off-by trailer"]
    return [
        f"signature and trailer are not stated separately: {sentence}"
        for sentence in found
        if TRAILER_IS_SIGNATURE.search(sentence) or not re.search(r"(?<!\w)-S\b", sentence) or not re.search(r"(?<!\w)-s\b", sentence)
    ]


def title_errors(text):
    """Return the sentences that apply Conventional Commits to anything but titles."""
    found = [sentence for sentence in sentences(text) if re.search(r"\bfollows? Conventional Commits\b", sentence)]
    if not found:
        return ["no sentence states the Conventional Commits rule"]
    return [f"rule is not about pull request titles: {sentence}" for sentence in found if not sentence.startswith("Pull request titles follow ")]


def thread_errors(text, ruleset):
    """Return where the review text disagrees with the thread rule of the ruleset."""
    rules = [rule for rule in ruleset["rules"] if rule["type"] == "pull_request"]
    if not any(rule["parameters"]["required_review_thread_resolution"] for rule in rules):
        return ["ruleset does not require resolved review threads"]
    errors = [f"comment without a thread cannot be resolved: {sentence}" for sentence in sentences(text) if COMMENT_RESOLVED.search(sentence)]
    if not any("each review thread is resolved" in sentence for sentence in sentences(text)):
        errors.append("no sentence states that each review thread is resolved")
    return errors


def checkpoint_errors(hooks, policy):
    """Return the checkpoint events the policy enables and lefthook does not run."""
    if not policy["enabled"]:
        return []
    events = ("tool", "stop") if policy["on_stop"] else ("tool",)
    errors = []
    for event in events:
        commands = (hooks.get(f"agent-checkpoint-{event}") or {}).get("commands") or {}
        runs = [command.get("run", "").split() for command in commands.values()]
        if not any(CHECKPOINT_SCRIPT in run and f"--event {event}" in " ".join(run) for run in runs):
            errors.append(f"lefthook.yml does not run the {event} checkpoint")
    return errors


class StatementTest(unittest.TestCase):
    """Base: a planted fault must change the text and be refused."""

    def assertFaultRefused(self, check, text, old, new, fragment):
        """Assert the text passes and the same text with one fault is refused."""
        self.assertEqual(check(text), [])
        planted = text.replace(old, new)
        self.assertNotEqual(planted, text, f"the fault did not apply: {old!r}")
        errors = check(planted)
        self.assertTrue(any(fragment in error for error in errors), errors)


class LicenceBadgeTest(StatementTest):
    def check(self, text):
        """Check a text against the repository's REUSE.toml."""
        return licence_badge_errors(text, read("REUSE.toml"))

    def test_badge_to_one_licence_text_is_refused(self):
        """A badge that links one of the two licence texts is refused."""
        self.assertFaultRefused(self.check, read("README.md"), "](REUSE.toml)\n<!--", "](LICENSE)\n<!--", "links LICENSE")
        self.assertFaultRefused(
            self.check, read("profile/README.md"), "profile/README.md#upstream-and-licence", "LICENSES/CC-BY-SA-4.0.txt", "LICENSES/CC-BY-SA-4.0.txt"
        )

    def test_badge_without_one_licence_is_refused(self):
        """A badge that names one of the two licences is refused."""
        for name in ("README.md", "profile/README.md"):
            with self.subTest(name=name):
                self.assertFaultRefused(self.check, read(name), "_·_CC--BY--SA--4.0", "", "does not name CC-BY-SA-4.0")

    def test_missing_badge_is_refused(self):
        """A text without a licence badge is refused."""
        self.assertEqual(self.check(""), ["licence badge or licence annotation is missing"])


class SignatureTest(StatementTest):
    def test_trailer_as_the_signature_is_refused(self):
        """A sentence that makes the trailer the signature is refused."""
        contributing = read("CONTRIBUTING.md")
        self.assertFaultRefused(
            signature_errors, contributing, "Commits are signed and carry a `Signed", "Commits are signed with a `Signed", "not stated separately"
        )
        self.assertFaultRefused(signature_errors, contributing, "git commit -s -S", "git commit -s", "not stated separately")

    def test_profile_without_the_signature_option_is_refused(self):
        """The profile must name the signature option next to the trailer option."""
        self.assertFaultRefused(signature_errors, read("profile/README.md"), " (`git commit -S`)", "", "not stated separately")

    def test_missing_statement_is_refused(self):
        """A text that never names the trailer is refused."""
        self.assertEqual(signature_errors("Commits are signed."), ["no sentence states the Signed-off-by trailer"])


class TitleRuleTest(StatementTest):
    def test_rule_about_commits_is_refused(self):
        """A rule that names commits where it means titles is refused."""
        for name in ("CONTRIBUTING.md", "profile/README.md"):
            with self.subTest(name=name):
                self.assertFaultRefused(title_errors, read(name), "Pull request titles follow", "Commits follow", "not about pull request titles")

    def test_missing_statement_is_refused(self):
        """A text that never states the rule is refused."""
        self.assertEqual(title_errors("Commits are signed."), ["no sentence states the Conventional Commits rule"])


class ReviewThreadTest(StatementTest):
    def setUp(self):
        """Read the ruleset the review text describes."""
        self.ruleset = json.loads(read(".github/rulesets/main.json"))

    def check(self, text):
        """Check a text against the repository's ruleset."""
        return thread_errors(text, self.ruleset)

    def test_resolving_every_comment_is_refused(self):
        """A text that asks to resolve comments instead of threads is refused."""
        text = read("CONTRIBUTING.md")
        self.assertFaultRefused(self.check, text, "each review thread is resolved", "every bot comment is resolved", "cannot be resolved")
        self.assertFaultRefused(self.check, text, ", and each review thread is resolved,", "", "no sentence states")

    def test_ruleset_without_the_thread_rule_is_refused(self):
        """The text is refused once the ruleset stops requiring resolved threads."""
        for rule in self.ruleset["rules"]:
            if rule["type"] == "pull_request":
                rule["parameters"]["required_review_thread_resolution"] = False
        self.assertEqual(self.check(read("CONTRIBUTING.md")), ["ruleset does not require resolved review threads"])


class CheckpointHookTest(StatementTest):
    def setUp(self):
        """Read the checkpoint policy the hook file must carry out."""
        self.policy = json.loads(read(".config/agent/checkpoint.json"))

    def check(self, text):
        """Check a lefthook text against the repository's checkpoint policy."""
        return checkpoint_errors(yaml.safe_load(text), self.policy)

    def test_missing_event_is_refused(self):
        """A hook file without one checkpoint job, or with the wrong event, is refused."""
        text = read("lefthook.yml")
        for event in ("tool", "stop"):
            with self.subTest(event=event):
                fragment = f"does not run the {event} checkpoint"
                self.assertFaultRefused(self.check, text, f"agent-checkpoint-{event}:", "agent-other:", fragment)
                self.assertFaultRefused(self.check, text, f"--event {event}", "--event other", fragment)

    def test_stop_job_is_needed_only_when_the_policy_enables_it(self):
        """Without on_stop only the tool event is required; disabled, none is."""
        hooks = yaml.safe_load(read("lefthook.yml"))
        del hooks["agent-checkpoint-stop"]
        self.assertEqual(checkpoint_errors(hooks, {"enabled": True, "on_stop": False}), [])
        self.assertEqual(checkpoint_errors({}, {"enabled": False, "on_stop": True}), [])


if __name__ == "__main__":
    unittest.main()
