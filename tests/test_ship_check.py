"""GET /projects/<p>/emit/check: before a Ship, is the token live and can it
write to this project's repository? Asked of GitHub now, not inferred from the
token being set (Andrey, 11-22)."""

from __future__ import annotations

import json

from mu_spec.github import GitHubError
from mu_spec.server import handle
from test_server import _Client, _emit_ready, call, prompts, store  # noqa: F401  (fixtures)


class Live(_Client):
    def __init__(self, push=True, user_error=None, repo_error=None):
        self.push, self.user_error, self.repo_error = push, user_error, repo_error

    def verify_token(self):
        if self.user_error:
            raise self.user_error
        return {"login": "mu-bot", "type": "Bot"}

    def can_label(self, repo):
        if self.repo_error:
            raise self.repo_error
        return self.push


def check(store, prompts, client):
    status, _ct, raw = handle("GET", "/projects/m/emit/check", store, prompts, None,
                              now_fn=lambda: 7.0, identity_client=client)
    return status, json.loads(raw)


def test_a_live_token_with_write_access_passes(store, prompts, monkeypatch):
    monkeypatch.setenv("MU_SPEC_GITHUB_TOKEN", "tok")
    _emit_ready(store, prompts)
    status, out = check(store, prompts, Live())
    assert status == 200
    assert out["ok"] is True and out["identity"]["login"] == "mu-bot" and out["push"] is True


def test_a_rejected_token_fails_with_why(store, prompts, monkeypatch):
    monkeypatch.setenv("MU_SPEC_GITHUB_TOKEN", "tok")
    _emit_ready(store, prompts)
    _, out = check(store, prompts, Live(user_error=GitHubError("Bad credentials", 401)))
    assert out["ok"] is False and "expired, revoked or mistyped" in out["reason"]


def test_a_repo_the_token_cannot_see_fails(store, prompts, monkeypatch):
    monkeypatch.setenv("MU_SPEC_GITHUB_TOKEN", "tok")
    _emit_ready(store, prompts)
    _, out = check(store, prompts, Live(repo_error=GitHubError("Not Found", 404)))
    assert out["ok"] is False and "cannot see" in out["reason"]


def test_read_only_access_fails(store, prompts, monkeypatch):
    monkeypatch.setenv("MU_SPEC_GITHUB_TOKEN", "tok")
    _emit_ready(store, prompts)
    _, out = check(store, prompts, Live(push=False))
    assert out["ok"] is False and "write" in out["reason"]


def test_no_token_or_no_repo_fails_without_asking_github(store, prompts, monkeypatch):
    monkeypatch.delenv("MU_SPEC_GITHUB_TOKEN", raising=False)
    _emit_ready(store, prompts)
    _, out = check(store, prompts, Live())
    assert out["ok"] is False and "token" in out["reason"]


def test_an_unreachable_github_is_a_failed_check_not_a_crash(store, prompts, monkeypatch):
    monkeypatch.setenv("MU_SPEC_GITHUB_TOKEN", "tok")
    _emit_ready(store, prompts)
    status, out = check(store, prompts, Live(user_error=OSError("no route to host")))
    assert status == 200 and out["ok"] is False and "reach" in out["reason"]


def test_the_check_never_carries_the_token(store, prompts, monkeypatch):
    monkeypatch.setenv("MU_SPEC_GITHUB_TOKEN", "ghp_secretcanary")
    _emit_ready(store, prompts)
    _s, _ct, raw = handle("GET", "/projects/m/emit/check", store, prompts, None,
                          now_fn=lambda: 7.0, identity_client=Live())
    assert "ghp_secretcanary" not in raw
