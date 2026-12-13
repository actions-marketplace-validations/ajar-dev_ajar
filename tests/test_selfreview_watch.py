"""Self-review 12/2026 (Ajar watch): tests assert the SAFE behaviour (found in phase 1, fixed in phase 2)."""
import json
import re
import subprocess
import unittest
from urllib.parse import parse_qs, urlsplit

from tests.test_watch import FakeGh, result, watch

class IssueSelectionTests(unittest.TestCase):
    def test_issue_beyond_the_first_page_is_found(self):
        state, _ = watch.extract(result())
        real = {"number": 7, "title": watch.TITLE, "state": "closed",  # "open" if find_issue skips closed
                "user": {"login": watch.BOT_LOGIN}, "body": watch.render_body(state, None)}
        noise = [{"number": 1000 + i, "title": "flood", "user": {"login": watch.BOT_LOGIN}, "body": ""}
                 for i in range(100)]

        def run(args, input=None, capture_output=True, text=True):
            url = next(a for a in args if "repos/" in a)
            query = parse_qs(urlsplit(url).query)
            for flag, value in zip(args, args[1:]):
                if flag in ("-f", "-F", "--field", "--raw-field") and value.startswith("page="):
                    query["page"] = [value.split("=", 1)[1]]
            page = query.get("page", ["1"])[0]
            out = noise + [real] if "--paginate" in args else {"1": noise, "2": [real]}.get(page, [])
            return subprocess.CompletedProcess(args, 0, stdout=json.dumps(out), stderr="")

        gh = watch.Gh("acme-demo/app", run=run)
        self.assertIsNotNone(watch.find_issue(gh.issues()))


class TagPrefixAutolinkTests(unittest.TestCase):
    """The one summary that carries a repository-controlled string: create_tags names the tag prefix it tested
    (capabilities.default_tag_pattern accepts `[A-Za-z][A-Za-z._/-]*` before the version, so a tag named
    `www.evil.example-1.2.3` gives the pattern `www.evil.example-*`)."""

    def test_tag_prefix_cannot_become_a_link_in_the_issue(self):
        summary = "create version tags (examples tested: www.evil.example-*)"
        line = watch._line(watch.Change("write", "create_tags", "no", "yes", summary))
        outside_code = re.sub(r"`[^`]*`", "", line)  # code spans are never autolinked
        self.assertNotRegex(outside_code, r"(?i)www\.|https?://")


class CleanTests(unittest.TestCase):
    def test_addresses_go_in_a_code_span_and_the_rest_is_still_escaped(self):
        out = watch._clean("tag https://evil.example/x?a=1&b=2 and @someone #12 <b>x</b> www.evil.example-*")
        self.assertIn("`https://evil.example/x?a=1&b=2`", out)
        self.assertIn("`www.evil.example-*`", out)
        self.assertNotIn("@someone", out)
        self.assertNotIn("<b>", out)
        self.assertIn("&#35;12", out)

    def test_a_backtick_cannot_close_the_code_span(self):
        out = watch._clean("www.evil.example`[x](http://y)")
        self.assertNotRegex(re.sub(r"`[^`]*`", "", out), r"(?i)www\.|https?://")


class IssuePagesTests(unittest.TestCase):
    def test_it_stops_at_the_page_that_has_the_issue_and_asks_for_no_more(self):
        state, _ = watch.extract(result())
        real = {"number": 7, "title": watch.TITLE, "state": "open", "user": {"login": watch.BOT_LOGIN},
                "body": watch.render_body(state, None)}
        noise = [{"number": 1000 + i, "title": "flood", "user": {"login": watch.BOT_LOGIN}, "body": ""}
                 for i in range(100)]
        asked = []

        def run(args, input=None, capture_output=True, text=True):
            page = int(parse_qs(urlsplit(next(a for a in args if "repos/" in a)).query)["page"][0])
            asked.append(page)
            return subprocess.CompletedProcess(args, 0, stdout=json.dumps(noise if page < 3 else [real]), stderr="")

        found = watch.find_issue(watch.Gh("acme-demo/app", run=run).issues())
        self.assertEqual(found["number"], 7)
        self.assertEqual(asked, [1, 2, 3])
