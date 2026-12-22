#!/usr/bin/env python3
"""Pin and verify the bytes behind a skill's remote reference URLs.

This is an opt-in network check, separate from the offline `trust pin`. It stores
a SHA-256 digest and size for named HTTPS references, never the response body.
Verification re-fetches and reports unchanged, changed, blocked or unreachable.
It is a content-identity check, not proof that the content is safe.
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import socket
from datetime import datetime, timezone
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qsl, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

DEFAULT_TIMEOUT_SECONDS = 10.0
MAX_BYTES = 4 * 1024 * 1024
BLOCKED_QUERY_KEYS = {
    "token", "access_token", "api_key", "apikey", "password", "authorization", "signature",
}
BLOCKED_HOST_SUFFIXES = (".localhost", ".local", ".internal")


class RemoteReferenceError(ValueError):
    """A usage, state or policy refusal; render this as a CLI error."""


class FetchError(Exception):
    """A reference could not be fetched; status is blocked or unreachable."""

    def __init__(self, status: str, detail: str):
        self.status = status
        self.detail = detail
        super().__init__(detail)


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _state_file(state_dir: str | None = None) -> Path:
    base = Path(state_dir).expanduser() if state_dir else Path.home() / ".local/share/skill-atlas"
    return base / "remote-references.json"


def normalize_url(value: str) -> str:
    """Return a pinned URL with its fragment removed, or refuse it.

    Only public HTTPS URLs are accepted. Credentials in URLs/query strings and
    local/private addresses are refused. DNS is checked again in fetch_reference.
    """
    if not isinstance(value, str):
        raise RemoteReferenceError("reference URL must be a string")
    raw = value.strip()
    if not raw or len(raw) > 2048 or any(not ch.isprintable() or ch.isspace() for ch in raw):
        raise RemoteReferenceError("reference URL is empty or contains whitespace/control characters")
    try:
        parts = urlsplit(raw)
    except ValueError as exc:
        raise RemoteReferenceError(f"invalid reference URL: {exc}") from None
    if parts.scheme != "https":
        raise RemoteReferenceError("only public HTTPS reference URLs are supported")
    if parts.username is not None or parts.password is not None:
        raise RemoteReferenceError("reference URLs with embedded credentials are refused")
    host = (parts.hostname or "").lower()
    if not host:
        raise RemoteReferenceError("reference URL has no host")
    if host == "localhost" or host.endswith(BLOCKED_HOST_SUFFIXES):
        raise RemoteReferenceError("local reference hosts are refused")
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        if not address.is_global:
            raise RemoteReferenceError("non-public reference addresses are refused")
    try:
        port = parts.port
    except ValueError:
        raise RemoteReferenceError("reference URL has an invalid port") from None
    netloc = f"[{host}]" if ":" in host else host
    if port is not None and port != 443:
        netloc = f"{netloc}:{port}"
    for key, _value in parse_qsl(parts.query, keep_blank_values=True):
        if key.lower() in BLOCKED_QUERY_KEYS:
            raise RemoteReferenceError("reference URL contains a credential-like query parameter")
    return urlunsplit(("https", netloc, parts.path or "/", parts.query, ""))


def _check_public_address(url: str, allow_private: bool = False) -> None:
    parts = urlsplit(url)
    host = parts.hostname or ""
    port = parts.port or 443
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError:
        raise FetchError("unreachable", "could not resolve the reference host") from None
    if not infos:
        raise FetchError("unreachable", "could not resolve the reference host")
    if allow_private:
        return
    for info in infos:
        address = str(info[4][0]).split("%", 1)[0]
        try:
            if not ipaddress.ip_address(address).is_global:
                raise FetchError("blocked", "reference host resolves to a non-public address")
        except ValueError:
            raise FetchError("blocked", "reference host returned an invalid address") from None


class _CheckedRedirectHandler(HTTPRedirectHandler):
    def __init__(self, allow_private: bool = False):
        super().__init__()
        self.allow_private = allow_private

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        try:
            checked = normalize_url(newurl)
        except RemoteReferenceError as exc:
            raise FetchError("blocked", f"redirect refused: {exc}") from None
        _check_public_address(checked, self.allow_private)
        return super().redirect_request(req, fp, code, msg, headers, checked)


def fetch_reference(url: str, timeout: float = DEFAULT_TIMEOUT_SECONDS,
                    allow_private: bool = False) -> dict:
    """Fetch one public HTTPS URL and return its digest and response metadata."""
    url = normalize_url(url)
    _check_public_address(url, allow_private)
    request = Request(url, headers={
        "User-Agent": "SkillAtlas-remote-reference/1",
        "Accept": "*/*",
        "Accept-Encoding": "identity",
    }, method="GET")
    opener = build_opener(_CheckedRedirectHandler(allow_private))
    try:
        with opener.open(request, timeout=timeout) as response:
            final_url = response.geturl()
            try:
                final_url = normalize_url(final_url)
            except RemoteReferenceError:
                raise FetchError("blocked", "response ended at a non-public URL") from None
            chunks = []
            total = 0
            while True:
                chunk = response.read(65536)
                if not chunk:
                    break
                total += len(chunk)
                if total > MAX_BYTES:
                    raise FetchError("blocked", f"reference body is larger than {MAX_BYTES} bytes")
                chunks.append(chunk)
            data = b"".join(chunks)
            headers = response.headers
            content_type = headers.get_content_type() if headers is not None else ""
            return {
                "url": url,
                "final_url": final_url,
                "digest": "sha256:" + hashlib.sha256(data).hexdigest(),
                "bytes": len(data),
                "content_type": content_type or "",
                "etag": headers.get("ETag", "") if headers is not None else "",
                "last_modified": headers.get("Last-Modified", "") if headers is not None else "",
            }
    except HTTPError as exc:
        status = exc.code
        exc.close()
        raise FetchError("unreachable", f"HTTP {status}") from None
    except (TimeoutError, socket.timeout):
        raise FetchError("unreachable", "timeout") from None
    except FetchError:
        raise
    except (URLError, OSError, HTTPException):
        raise FetchError("unreachable", "network error") from None


def _load_state(state_dir: str | None = None) -> tuple[Path, dict]:
    path = _state_file(state_dir)
    if not path.exists():
        return path, {"schema_version": 1, "references": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise RemoteReferenceError(f"invalid remote reference state: {exc}") from None
    if (not isinstance(data, dict) or data.get("schema_version") != 1
            or not isinstance(data.get("references"), dict)):
        raise RemoteReferenceError(f"invalid remote reference state: {path}")
    return path, data


def _save_state(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def _public_record(record: dict) -> dict:
    return {
        "url": record["url"],
        "digest": record.get("digest", ""),
        "bytes": record.get("bytes", 0),
        "pinned_at": record.get("pinned_at"),
        "final_url": record.get("final_url", record["url"]),
        "content_type": record.get("content_type", ""),
        "etag": record.get("etag", ""),
        "last_modified": record.get("last_modified", ""),
        "skills": record.get("skills", []),
    }


def pin(path: str, urls: list[str], state_dir: str | None = None,
        timeout: float = DEFAULT_TIMEOUT_SECONDS, allow_private: bool = False) -> dict:
    """Fetch and record the named reference URLs for one skill path."""
    if not urls:
        raise RemoteReferenceError("at least one --url is required")
    root = Path(path).expanduser().resolve()
    if not root.is_dir():
        raise RemoteReferenceError(f"skill path is not a directory: {root}")
    state_path, state = _load_state(state_dir)
    references = state["references"]
    checked = list(dict.fromkeys(normalize_url(url) for url in urls))
    pinned = []
    for url in checked:
        fetched = fetch_reference(url, timeout=timeout, allow_private=allow_private)
        previous = references.get(url, {})
        skills = sorted(set(previous.get("skills", [])) | {str(root)})
        record = {
            "url": url,
            "final_url": fetched["final_url"],
            "digest": fetched["digest"],
            "bytes": fetched["bytes"],
            "content_type": fetched["content_type"],
            "etag": fetched["etag"],
            "last_modified": fetched["last_modified"],
            "pinned_at": _now(),
            "skills": skills,
        }
        references[url] = record
        pinned.append(_public_record(record))
    _save_state(state_path, state)
    return {
        "status": "pinned",
        "action": "pin",
        "path": str(root),
        "state_file": str(state_path),
        "count": len(pinned),
        "references": pinned,
        "notes": [
            "Only the named public HTTPS URLs were fetched; Skill Atlas did not execute or follow links inside the content.",
            "Only the SHA-256 digest, size and response metadata are stored; the body is not kept.",
            "A matching digest means the bytes match the pin, not that the content is safe.",
        ],
    }


def verify(path: str, state_dir: str | None = None,
           timeout: float = DEFAULT_TIMEOUT_SECONDS, allow_private: bool = False) -> dict:
    """Re-fetch the pinned reference URLs for one skill path and compare digests."""
    root = Path(path).expanduser().resolve()
    _state_path, state = _load_state(state_dir)
    selected = [(url, record) for url, record in state["references"].items()
                if str(root) in record.get("skills", [])]
    if not selected:
        return {
            "status": "no-references",
            "action": "verify",
            "path": str(root),
            "checked_at": _now(),
            "summary": {"unchanged": 0, "changed": 0, "unreachable": 0, "blocked": 0},
            "references": [],
            "notes": ["No remote references are pinned for this path."],
        }
    results = []
    counts = {"unchanged": 0, "changed": 0, "unreachable": 0, "blocked": 0}
    for url, record in selected:
        try:
            fetched = fetch_reference(url, timeout=timeout, allow_private=allow_private)
        except FetchError as exc:
            counts[exc.status] += 1
            results.append({"url": url, "status": exc.status, "detail": exc.detail,
                            "expected_digest": record.get("digest")})
            continue
        except RemoteReferenceError as exc:
            counts["blocked"] += 1
            results.append({"url": url, "status": "blocked", "detail": str(exc),
                            "expected_digest": record.get("digest")})
            continue
        item = {
            "url": url,
            "status": "unchanged" if fetched["digest"] == record.get("digest") else "changed",
            "expected_digest": record.get("digest"),
            "observed_digest": fetched["digest"],
            "expected_bytes": record.get("bytes"),
            "observed_bytes": fetched["bytes"],
            "final_url": fetched["final_url"],
        }
        counts[item["status"]] += 1
        results.append(item)
    if counts["changed"]:
        status = "changed"
    elif counts["unreachable"] or counts["blocked"]:
        status = "check-incomplete"
    else:
        status = "unchanged"
    return {
        "status": status,
        "action": "verify",
        "path": str(root),
        "checked_at": _now(),
        "summary": counts,
        "references": results,
        "notes": [
            "This run fetches only the pinned URLs; it does not crawl links or execute content.",
            "A matching digest means the bytes are the same as the pin, not that they are safe.",
            "No background check runs: a URL can change after this verification.",
        ],
    }


def list_references(path: str | None = None, state_dir: str | None = None) -> dict:
    """List stored reference pins without making network requests."""
    _state_path, state = _load_state(state_dir)
    root = str(Path(path).expanduser().resolve()) if path else None
    selected = [record for record in state["references"].values()
                if root is None or root in record.get("skills", [])]
    return {
        "status": "listed",
        "action": "list",
        "path": root,
        "count": len(selected),
        "references": [_public_record(record) for record in selected],
    }


def render_markdown(result: dict) -> str:
    lines = ["# Remote reference pins", "", f"- status: {result['status']}"]
    if result.get("path"):
        lines.append(f"- path: {result['path']}")
    if result.get("state_file"):
        lines.append(f"- state file: {result['state_file']}")
    if "summary" in result:
        lines.append("- summary: " + ", ".join(
            f"{key} {value}" for key, value in result["summary"].items()))
    for item in result.get("references", []):
        if "status" in item and item["status"] in {"unchanged", "changed", "unreachable", "blocked"}:
            text = f"- [{item['status']}] {item['url']}"
            if item.get("detail"):
                text += f" — {item['detail']}"
            elif item.get("observed_digest"):
                text += f" — {item['observed_digest']}"
            lines.append(text)
        else:
            lines.append(f"- {item['url']} — {item.get('digest', '')} ({item.get('bytes', 0)} bytes)")
    for note in result.get("notes", []):
        lines.append(f"- note: {note}")
    return "\n".join(lines)
