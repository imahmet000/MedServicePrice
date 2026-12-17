"""Strict validation before any price transaction."""
import re
import unicodedata
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit


def normalized(value):
    return ' '.join(unicodedata.normalize('NFKC', value).split())


def text(value, field, limit=1000):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError('Invalid ' + field)
    return normalized(value)


def url(value):
    parsed = urlsplit(text(value, 'URL', 2048))
    if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password or parsed.port not in (None, 443):
        raise ValueError('Only public HTTPS URLs without credentials are supported')
    return value


def timestamp(value):
    result = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if result.tzinfo is None or result > datetime.now(timezone.utc) + timedelta(minutes=5):
        raise ValueError('Invalid observation timestamp')
    return result


def amount(value):
    # No stripping arbitrary non-digits: 8 500 / 11 050 must not become 850011050.
    value = normalized(value).replace('₸', '').strip()
    if not re.fullmatch(r'(?:\d{1,3}(?: \d{3})+|\d+)', value):
        raise ValueError('Ambiguous KZT amount: ' + value)
    return int(value.replace(' ', ''))


def validate_batch(batch, source):
    if not isinstance(batch, dict) or batch.get('source_key') != source['key']:
        raise ValueError('Source mismatch')
    if batch.get('source_url') != source['url'] or batch.get('currency') != 'KZT':
        raise ValueError('Wrong source URL or currency')
    timestamp(batch['observed_at'])
    if type(batch.get('complete')) is not bool or batch.get('scope') != source['scope']:
        raise ValueError('Explicit completeness and matching scope required')
    rows = batch.get('rows')
    if not isinstance(rows, list) or not rows or len(rows) > 10000:
        raise ValueError('Empty or oversized price list; previous prices retained')
    keys, identities = set(), set()
    for row in rows:
        for key in ('key', 'name', 'category', 'evidence'):
            row[key] = text(row.get(key), key)
        key = row['key']
        identity = (row['name'].casefold(), normalized(row.get('note', '')).casefold())
        if key in keys or identity in identities:
            raise ValueError('Duplicate price identity')
        keys.add(key)
        identities.add(identity)
        kind, price, upper = row.get('kind'), row.get('price'), row.get('max_price')
        if kind not in ('exact', 'from', 'range', 'promotion', 'clarify'):
            raise ValueError('Invalid price kind')
        if kind == 'clarify':
            if price is not None or upper is not None:
                raise ValueError('Unconfirmed price must be null')
        elif type(price) is not int or not 0 <= price <= 100000000:
            raise ValueError('Invalid KZT price')
        if kind == 'range':
            if type(upper) is not int or not price <= upper <= 100000000:
                raise ValueError('Invalid price range')
        elif upper is not None:
            raise ValueError('Unexpected maximum price')
        if not isinstance(row.get('note', ''), str) or len(row.get('note', '')) > 2000:
            raise ValueError('Invalid note')
        if kind != 'exact' and not row.get('note'):
            raise ValueError('Qualified prices require a note')
    withdrawn = batch.get('withdrawn', [])
    if not isinstance(withdrawn, list) or any(not isinstance(k, str) or not k or k in keys for k in withdrawn):
        raise ValueError('Invalid withdrawn identities')
    return batch
