"""Deterministic pagination and allowlisted sorting helpers."""

from __future__ import annotations

import base64
import hmac
import json
from typing import Any, Iterable, Sequence

DEFAULT_LIMIT = 20
MAX_LIMIT = 100


def paginate_and_sort(
    items: Sequence[dict[str, Any]],
    *,
    limit: int = DEFAULT_LIMIT,
    cursor: int | str = 0,
    cursor_secret: bytes | None = None,
    sort_keys: Sequence[tuple[str, str]] | None = None,
    tie_breaker: str | None = None,
    sort_by: str | None = None,
    sort_dir: str = "asc",
    allowed_sort_fields: Iterable[str] = (),
    max_limit: int = MAX_LIMIT,
) -> dict[str, Any]:
    """Sort and paginate a list of dict records with strict bounds and allowlisting."""
    if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
        raise ValueError("limit must be a positive integer")
    limit = min(limit, max_limit)

    if sort_keys is not None and sort_by is not None:
        raise ValueError("Choose sort_keys or sort_by")
    if sort_dir.lower() not in ("asc", "desc"):
        raise ValueError("Invalid sort direction")
    keys = list(sort_keys or [])
    if sort_by is not None:
        keys.append((sort_by, sort_dir))
    if tie_breaker is not None and not any(k == tie_breaker for k, _ in keys):
        keys.append((tie_breaker, "asc"))
    allowed = set(allowed_sort_fields)
    order = []
    for field, direction in keys:
        if field not in allowed or direction.lower() not in ("asc", "desc"):
            raise ValueError("Invalid sort field or direction")
        order.append([field, direction.lower()])

    def encode(offset):
        body = json.dumps([offset, order], separators=(",", ":")).encode()
        signature = hmac.digest(cursor_secret, body, "sha256")
        return base64.urlsafe_b64encode(signature + body).decode("ascii")

    if cursor_secret is not None:
        if not isinstance(cursor_secret, bytes) or not cursor_secret:
            raise ValueError("A nonempty cursor secret is required")
        if isinstance(cursor, str):
            try:
                raw = base64.b64decode(cursor, altchars=b"-_", validate=True)
                signature, body = raw[:32], raw[32:]
                if not hmac.compare_digest(signature, hmac.digest(cursor_secret, body, "sha256")):
                    raise ValueError
                offset, original = json.loads(body)
                if original != order or encode(offset) != cursor:
                    raise ValueError
                cursor = offset
            except (TypeError, ValueError) as exc:
                raise ValueError("Invalid cursor for this ordering") from exc
        elif cursor != 0:
            raise ValueError("Expected an opaque cursor")
    if type(cursor) is not int or cursor < 0:
        raise ValueError("cursor must be a non-negative integer")

    records = list(items)
    # Stable sorts from least to most significant allow mixed directions.
    for field, direction in reversed(order):
        records.sort(
            key=lambda r: (r.get(field) is None, r.get(field)), reverse=direction == "desc"
        )

    total = len(records)
    page = records[cursor : cursor + limit]
    next_index = cursor + len(page)
    has_more = next_index < total

    return {
        "items": page,
        "meta": {
            "total": total,
            "limit": limit,
            "cursor": encode(cursor) if cursor_secret else cursor,
            "next_cursor": (
                (encode(next_index) if cursor_secret else next_index) if has_more else None
            ),
            "has_more": has_more,
        },
    }
