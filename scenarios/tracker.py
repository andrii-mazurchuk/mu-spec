"""The GitHub a scenario ships into: the REAL client, with only its transport
swapped (`_request`), so every method's own logic runs and the stand-in can
never accept a call the real client would not make (memory:
a-fake-must-not-outgrow-the-real-client).

`Tracker(repo)` answers from memory. `Tracker(repo, token=...)` sends to the
real GitHub. Both count writes and can die after the k-th hold, and both give
the consumer's moves (`claim`, `close`) through the same REST paths.
"""

from __future__ import annotations

import re
import urllib.parse

from mu_spec import github

HOLD = "mu-spec:editing"


class Killed(BaseException):
    """A process death mid-Ship. BaseException on purpose: emit catches
    GitHubError per unit, and a kill must not be caught."""


class Tracker(github.GitHub):
    def __init__(self, repo: str, token: str | None = None) -> None:
        super().__init__(token or "fake-token", pace=1.0 if token else 0.0)
        self.repo, self.real = repo, token is not None
        self.writes = 0
        self.die_after_hold: int | None = None
        self._issues: dict[int, dict] = {}  # memory mode only
        self._n = 0

    # -- the swapped transport ------------------------------------------------
    def _request(self, method, path, payload):
        if method != "GET":
            self.writes += 1
        out = super()._request(method, path, payload) if self.real else \
            self._memory(method, path, payload or {})
        if (method == "POST" and path.endswith("/labels") and self.die_after_hold is not None
                and HOLD in (payload or {}).get("labels", [])):
            self.die_after_hold -= 1
            if self.die_after_hold <= 0:
                self.die_after_hold = None
                raise Killed(path)
        return out

    # -- the consumer's moves, through the same paths -------------------------
    def claim(self, number: int, label: str) -> None:
        if self.real:  # the label must exist before an issue can carry it
            try:
                super()._request("POST", f"/repos/{self.repo}/labels", {"name": label})
            except github.GitHubError:
                pass
        self.add_labels(self.repo, number, [label])

    def close(self, number: int, reason: str = "completed") -> None:
        self.close_issue(self.repo, number, reason)

    def labels(self, number: int) -> list[str]:
        return self.issue_state(self.repo, number)["labels"]

    def held(self) -> list[int]:
        """Issues carrying the hold, read off each issue (search lags)."""
        return sorted(i["number"] for i in self.open_issues(self.repo) if HOLD in i["labels"])

    # -- memory mode: the slice of GitHub's REST the client uses --------------
    def _memory(self, method: str, path: str, body: dict):
        url = urllib.parse.urlparse(path)
        query = dict(urllib.parse.parse_qsl(url.query))
        p = url.path
        if p == "/user":
            return {"login": "scenario-bot", "type": "Bot"}
        if p == f"/repos/{self.repo}":
            return {"permissions": {"push": True}}
        base = f"/repos/{self.repo}/issues"
        if p == base and method == "POST":
            self._n += 1
            self._issues[self._n] = {
                "id": 10_000 + self._n, "number": self._n, "title": body["title"],
                "body": body["body"], "labels": list(dict.fromkeys(body.get("labels", []))),
                "state": "open", "state_reason": None, "blocked_by": [], "subs": []}
            return self._view(self._issues[self._n])
        if p == base and method == "GET":
            rows = [self._view(i) for i in self._issues.values() if i["state"] == "open"]
            return self._page(rows, query)
        m = re.match(rf"^{re.escape(base)}/(\d+)(/.*)?$", p)
        if not m or int(m.group(1)) not in self._issues:
            raise github.GitHubError(f"GitHub answered 404: {method} {path}", status=404)
        issue, rest = self._issues[int(m.group(1))], m.group(2) or ""
        if rest == "" and method == "GET":
            return self._view(issue)
        if rest == "" and method == "PATCH":
            issue.update({k: v for k, v in body.items() if k in ("title", "body", "state", "state_reason")})
            if "labels" in body:
                issue["labels"] = list(body["labels"])
            return self._view(issue)
        if rest == "/labels" and method == "POST":
            issue["labels"] += [l for l in body["labels"] if l not in issue["labels"]]
            return {}
        if rest.startswith("/labels/") and method == "DELETE":
            name = urllib.parse.unquote(rest[len("/labels/"):])
            if name not in issue["labels"]:
                raise github.GitHubError("GitHub answered 404: Label does not exist", status=404)
            issue["labels"].remove(name)
            return {}
        if rest == "/dependencies/blocked_by":
            if method == "POST":
                if body["issue_id"] in issue["blocked_by"]:
                    raise github.GitHubError("GitHub answered 422: already blocked", status=422)
                issue["blocked_by"].append(body["issue_id"])
                return {}
            return self._page([self._view(self._by_id(i)) for i in issue["blocked_by"]], query)
        if rest.startswith("/dependencies/blocked_by/") and method == "DELETE":
            blocker = int(rest.rsplit("/", 1)[1])
            if blocker not in issue["blocked_by"]:
                raise github.GitHubError("GitHub answered 404: not blocked by it", status=404)
            issue["blocked_by"].remove(blocker)
            return {}
        if rest == "/sub_issues":
            if method == "POST":
                if body["sub_issue_id"] not in issue["subs"]:
                    issue["subs"].append(body["sub_issue_id"])
                return {}
            return self._page([self._view(self._by_id(i)) for i in issue["subs"]], query)
        if rest == "/sub_issue" and method == "DELETE":
            issue["subs"] = [i for i in issue["subs"] if i != body["sub_issue_id"]]
            return {}
        raise github.GitHubError(f"GitHub answered 404: {method} {path}", status=404)

    def _by_id(self, iid: int) -> dict:
        return next(i for i in self._issues.values() if i["id"] == iid)

    @staticmethod
    def _view(issue: dict) -> dict:
        return {"id": issue["id"], "number": issue["number"], "html_url": f"fake://{issue['number']}",
                "title": issue["title"], "body": issue["body"], "state": issue["state"],
                "state_reason": issue["state_reason"],
                "labels": [{"name": l} for l in issue["labels"]]}

    @staticmethod
    def _page(rows: list, query: dict) -> dict:
        size, page = int(query.get("per_page", 100)), int(query.get("page", 1))
        return {"data": rows[(page - 1) * size: page * size]}
