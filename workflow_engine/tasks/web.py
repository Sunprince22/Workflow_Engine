"""Fetching data from other systems."""
from __future__ import annotations

import json
import os
import urllib.request
from urllib.parse import urlsplit

from ..worker import task

MAX_BYTES = 1_000_000


class NoRedirects(urllib.request.HTTPRedirectHandler):
    """A redirect could lead to a place that is not on the allowed list, so none are followed."""

    def redirect_request(self, *args, **kwargs):
        return None


@task("web.get_json")
def get_json(data, ctx):
    """Input: url. Only hosts listed in WORKFLOW_WEB_HOSTS (host or host:port, split by commas) can be reached."""
    parts = urlsplit(data["url"])
    allowed = {h.strip() for h in os.environ.get("WORKFLOW_WEB_HOSTS", "").split(",") if h.strip()}
    if parts.scheme not in ("http", "https") or parts.netloc not in allowed:
        raise ValueError(f"'{parts.hostname}' is not on the allowed list")
    request = urllib.request.Request(data["url"], headers={"Accept": "application/json"})
    with urllib.request.build_opener(NoRedirects, urllib.request.ProxyHandler({})).open(request, timeout=20) as answer:
        body = answer.read(MAX_BYTES + 1)
        status = answer.status
    if len(body) > MAX_BYTES:
        raise ValueError("the answer is too big")
    return {"status": status, "data": json.loads(body)}
