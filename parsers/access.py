"""Fail-closed network access for explicitly reviewed sources. No retries/bypass."""
import hashlib
import ipaddress
import socket
import time
from datetime import datetime, timezone
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.robotparser import RobotFileParser

from parsers.validation import timestamp, url

AGENT = 'MedServicePrice/1.0'


class AccessDenied(ValueError):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise AccessDenied('Redirect requires a new source/policy review')


class Fetcher:
    def __init__(self):
        self.last_request = {}
        self.opener = build_opener(NoRedirect())

    def get(self, target, interval=10):
        url(target)
        host = urlsplit(target).hostname
        addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        if not addresses or any(not ipaddress.ip_address(a[4][0]).is_global for a in addresses):
            raise AccessDenied('Non-public network destination')
        delay = max(10, interval) - (time.monotonic() - self.last_request.get(host, 0))
        if delay > 0:
            time.sleep(delay)
        self.last_request[host] = time.monotonic()
        req = Request(target, headers={'User-Agent': AGENT, 'Accept': 'text/html,text/plain'})
        with self.opener.open(req, timeout=20) as response:
            if response.status != 200:
                raise AccessDenied('Non-200 response')
            data = response.read(2_000_001)
            if len(data) > 2_000_000:
                raise ValueError('Response too large')
            if response.headers.get_content_type() not in ('text/plain', 'text/html'):
                raise ValueError('Unexpected response format')
            return data.decode('utf-8', 'strict')

    def price_page(self, source):
        policy = source['policy']
        if source['mode'] != 'automatic' or policy.get('decision') != 'allowed':
            raise AccessDenied(policy['reason'])
        reviewed = timestamp(policy['reviewed_at'])
        if (datetime.now(timezone.utc) - reviewed).days > 30:
            raise AccessDenied('Access policy review expired')
        if not policy.get('basis') or not policy.get('terms_sha256'):
            raise AccessDenied('Documented permission and terms fingerprint required')
        host = urlsplit(source['url']).netloc
        robots_url = 'https://' + host + '/robots.txt'
        robots = self.get(robots_url)
        if '<html' in robots.lower() or 'user-agent:' not in robots.lower():
            raise AccessDenied('Unrecognized robots.txt; manual review required')
        # Wildcard/$ semantics vary between robot parsers; never guess.
        for line in robots.splitlines():
            if line.lower().startswith(('allow:', 'disallow:')) and any(c in line for c in ('*', '$')):
                raise AccessDenied('Complex robots rules require manual review')
        rp = RobotFileParser()
        rp.parse(robots.splitlines())
        terms_url = policy['terms_url']
        if urlsplit(terms_url).netloc != host:
            raise AccessDenied('Terms must be reviewed on the same official host')
        if not all(rp.can_fetch(AGENT, u) for u in (source['url'], terms_url)):
            raise AccessDenied('robots.txt disallows access')
        interval = max(10, rp.crawl_delay(AGENT) or 0)
        rate = rp.request_rate(AGENT)
        if rate:
            interval = max(interval, rate.seconds / rate.requests)
        if interval > 60:
            raise AccessDenied('Site requires long delays; use manual import')
        terms = self.get(terms_url, interval)
        if hashlib.sha256(terms.encode()).hexdigest() != policy['terms_sha256']:
            raise AccessDenied('Terms changed; new review required')
        return self.get(source['url'], interval)
