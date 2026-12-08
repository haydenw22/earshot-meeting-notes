"""Publish/unpublish a meeting as a public Earshot Plus page.

POST /v1/share uploads the meeting's structured notes; the server renders and
hosts a branded page reachable only by its unguessable URL. DELETE
/v1/share/{meeting_id} takes it down. Both raise CloudError with friendly copy
on failure (same conventions as the other cloud providers).

Both say which library the meeting id belongs to. Ids come from this
computer's own database, so the same account's other computer (or this one
after a reinstall) has a different meeting with the same id; on the id alone,
sharing it replaced the page behind a link that had already been sent out.
They also send the link this meeting already has, which is how the server
recognises a page made before libraries were sent as this library's own.
"""
from __future__ import annotations

import httpx

from ..integrations.cloud_sync import ensure_library_id
from ..transcription.earshot_client import CLOUD_UNREACHABLE, CloudError, _friendly
from .earshot_llm import _post_json
from .share import to_share_payload


def library_id(cfg) -> str:
    """The id of this computer's meeting library (the one Cloud sync uses),
    made and saved the first time it is needed: a meeting can be shared with
    Cloud sync switched off. Call it on the UI thread, since it may write the
    settings file."""
    had = bool((cfg.cloud_sync_library_id or "").strip())
    lib = ensure_library_id(cfg)
    if not had:
        cfg.save()
    return lib


def publish(m, *, base_url: str, token: str, include_transcript: bool = False,
            library_id: str = "") -> str:
    """Create or update the public page for meeting `m` of library
    `library_id`. Returns the share URL (stable across re-shares of the same
    meeting)."""
    payload = to_share_payload(m, include_transcript=include_transcript)
    if library_id:
        payload["library_id"] = library_id
    if m.share_url:
        payload["share_url"] = m.share_url
    data = _post_json(base_url, token, "/v1/share", payload)
    url = (data.get("url") or "").strip()
    # https only, except loopback (mirrors the cloud_api_base rule for dev)
    ok = url.startswith("https://") or url.startswith(("http://127.0.0.1", "http://localhost"))
    if not ok:
        raise CloudError("Earshot Plus returned an unexpected share URL.")
    return url


def unpublish(meeting_id: int, *, base_url: str, token: str, timeout: float = 30.0,
              library_id: str = "", share_url: str = "") -> None:
    """Take the meeting's public page down. Idempotent. `share_url` is the
    link being removed: with it the server finds the page even when it was
    made before libraries were sent."""
    if not token:
        raise CloudError("You're not signed in to Earshot Plus — sign in from the Account page.")
    base = (base_url or "").rstrip("/")
    if not base:
        raise CloudError("No Earshot Plus server URL configured.")
    params = {k: v for k, v in (("library_id", library_id), ("share_url", share_url)) if v}
    try:
        resp = httpx.delete(
            f"{base}/v1/share/{int(meeting_id)}",
            params=params or None,
            headers={"Authorization": f"Bearer {token}"},
            timeout=httpx.Timeout(timeout, connect=min(15.0, timeout)),
        )
    except (httpx.ConnectError, httpx.ConnectTimeout) as e:
        raise CloudError(CLOUD_UNREACHABLE) from e
    except httpx.HTTPError as e:
        raise CloudError(f"Could not reach Earshot Plus: {e}") from e
    if resp.status_code != 200:
        raise _friendly(resp)
