"""Deterministic pagination and allowlisted sorting helpers."""

from __future__ import annotations

import base64
import hashlib
import re
import hmac
import json
from typing import Any, Iterable, Sequence

DEFAULT_LIMIT = 20
MAX_LIMIT = 100


def filter_items(items, filters, *, allowed_filter_fields):
    """Combine (field, operator, operand) filters with AND."""
    allowed = set(allowed_filter_fields)
    records = list(items)
    for field, op, operand in filters:
        if field not in allowed or op not in ("eq", "in", "gte", "lte", "contains"):
            raise ValueError("Unsupported filter field or operator")
        if op == "in" and not isinstance(operand, (tuple, list)):
            raise ValueError("in requires an array")
        if op == "contains" and not isinstance(operand, str):
            raise ValueError("contains requires text")

        def matches(row):
            if field not in row:
                return False
            value = row[field]
            if op == "eq":
                return value == operand
            if op == "in":
                return value in operand
            if op == "contains":
                return isinstance(value, str) and operand.casefold() in value.casefold()
            try:
                return value >= operand if op == "gte" else value <= operand
            except TypeError:
                return False

        records = [row for row in records if matches(row)]
    return records


def paginate_and_sort(
    items: Sequence[dict[str, Any]],
    *,
    limit: int = DEFAULT_LIMIT,
    cursor: int | str = 0,
    page: int | None = None,
    max_offset: int | None = None,
    cursor_secret: bytes | None = None,
    sort_keys: Sequence[tuple[str, str]] | None = None,
    tie_breaker: str | None = None,
    sort_by: str | None = None,
    sort_dir: str = "asc",
    allowed_sort_fields: Iterable[str] = (),
    filters=(),
    allowed_filter_fields=(),
    max_limit: int = MAX_LIMIT,
    fields: Sequence[str] | None = None,
    allowed_fields: Iterable[str] | None = None,
) -> dict[str, Any]:
    """Sort and paginate a list of dict records with strict bounds and allowlisting."""
    if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
        raise ValueError("limit must be a positive integer")
    if type(max_limit) is not int or max_limit < 1:
        raise ValueError("max_limit must be a positive integer")
    limit = min(limit, max_limit)
    if max_offset is not None and (type(max_offset) is not int or max_offset < 0):
        raise ValueError("max_offset must be a non-negative integer")
    if page is not None:
        if type(page) is not int or page < 1:
            raise ValueError("page must be a positive integer")
        if type(cursor) is not int or cursor != 0 or cursor_secret is not None:
            raise ValueError("page cannot be combined with a cursor or cursor_secret")
        cursor = (page - 1) * limit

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

    filters = list(filters)
    # Bind the cursor to the query without embedding filter values in the token.
    if cursor_secret and filters:
        query = json.dumps(filters, sort_keys=True).encode()
        order_context = [order, hmac.digest(cursor_secret, query, "sha256").hex()]
    else:
        order_context = order

    def encode(offset):
        body = json.dumps([offset, order_context], separators=(",", ":")).encode()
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
                if original != order_context or encode(offset) != cursor:
                    raise ValueError
                cursor = offset
            except (TypeError, ValueError) as exc:
                raise ValueError("Invalid cursor for this ordering") from exc
        elif cursor != 0:
            raise ValueError("Expected an opaque cursor")
    if type(cursor) is not int or cursor < 0:
        raise ValueError("cursor must be a non-negative integer")

    if max_offset is not None and cursor > max_offset:
        raise ValueError(f"Offset {cursor} exceeds max_offset={max_offset}")

    records = filter_items(items, filters, allowed_filter_fields=allowed_filter_fields)
    # Stable sorts from least to most significant allow mixed directions.
    for field, direction in reversed(order):
        records.sort(
            key=lambda r: (r.get(field) is None, r.get(field)), reverse=direction == "desc"
        )

    if fields is not None:
        if isinstance(fields, str) or any(not isinstance(key, str) for key in fields):
            raise ValueError("fields must be a sequence of field names")
        known = set(allowed_fields) if allowed_fields is not None else {
            key for record in records for key in record
        }
        if (allowed_fields is not None or records) and not set(fields) <= known:
            raise ValueError("Unknown projection field")

    total = len(records)
    rows = records[cursor : cursor + limit]
    if fields is not None:
        rows = [{key: row[key] for key in fields if key in row} for row in rows]
    next_index = cursor + len(rows)
    has_more = next_index < total
    next_cursor = None
    if has_more and (max_offset is None or next_index <= max_offset):
        next_cursor = encode(next_index) if cursor_secret else next_index

    meta = {
        "total": total,
        "limit": limit,
        "cursor": encode(cursor) if cursor_secret else cursor,
        "next_cursor": next_cursor,
        "has_more": has_more,
    }
    if page is not None:
        meta["current_page"] = page
        meta["total_pages"] = (total + limit - 1) // limit
    return {"items": rows, "meta": meta}


def canonical_page(page):
    """Use these bytes for the response body when issuing a strong ETag."""
    return json.dumps(page, sort_keys=True, ensure_ascii=False, allow_nan=False,
                      separators=(",", ":")).encode("utf-8")


def page_etag(page, *, weak=True):
    digest = hashlib.sha256(canonical_page(page)).hexdigest()
    return ('W/' if weak else '') + '"' + digest + '"'


def if_none_match(header, etag):
    """For GET/HEAD, return True when a current representation qualifies for 304."""
    if not header or not etag:
        return False
    if header.strip() == "*":
        return True
    # Commas can appear inside quoted opaque tags.
    matches = re.fullmatch(r'\s*(?:W/)?"[^"]*"(?:\s*,\s*(?:W/)?"[^"]*")*\s*', header)
    return bool(matches) and etag.removeprefix("W/") in re.findall(r'"[^"]*"', header)
