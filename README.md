# ds-project-2

DS Project 2 - Public repository with tracked engineering issues.

## Pagination and Sorting

`pagination.py` provides `paginate_and_sort` with bounded page limits, cursor pagination, and allowlisted sorting.

### Numbered pages and offset limits

`paginate_and_sort(items, page=2, limit=25, max_offset=1000)` starts at
offset 25. The offset uses the limit after applying `max_limit`. Supply a
positive integer page without a nonzero cursor or a signing secret.
Numbered responses add `current_page` and `total_pages` to `meta`. The
total counts filtered results, with zero pages for an empty result.
A page past the end returns no items and keeps the requested page number.

The optional `max_offset` is an inclusive, nonnegative starting offset.
It applies to numbered pages and both integer and signed cursors. Larger
offsets raise `ValueError` before reading the records. If more records
exist beyond the allowed next offset, `has_more` stays true but
`next_cursor` is `None`. By default there is no offset cap.

## Run Tests

```bash
python -m unittest -v
```

## Token bucket rate limiting

Wrap a WSGI application with `TokenBucket` instead of the fixed-window
`RateLimit` to allow short bursts while limiting sustained traffic.

```python
from rate_limit import TokenBucket

app = TokenBucket(app, capacity=10, refill_rate=2.5)
```

Each client starts with ten tokens in this example. A request costs one token.
The bucket refills continuously at 2.5 tokens per second up to ten. Rejected
requests cost nothing. On success, `X-RateLimit-Reset` gives seconds until
full. On HTTP 429, it and `Retry-After` give seconds until the next token,
rounded up. Remaining capacity counts whole tokens.

State is local to one process. The default key is `REMOTE_ADDR`. Pass
`key` for a different client identifier, `enabled=False` to bypass limiting,
or `clock` for a monotonic time source in seconds.
