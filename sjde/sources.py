"""公開求人ボードだけを取得する。求人本文のリンクは巡回しない。"""
import hashlib
import html
import json
import re
import time
from datetime import datetime, timezone
from html.parser import HTMLParser
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

ENDPOINTS = {
    "greenhouse": "https://boards-api.greenhouse.io/v1/boards/{}/jobs?content=true",
    "lever": "https://api.lever.co/v0/postings/{}?mode=json",
    "lever-eu": "https://api.eu.lever.co/v0/postings/{}?mode=json",
    "ashby": "https://api.ashbyhq.com/posting-api/job-board/{}?includeCompensation=true",
}


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def fetch_json(url, payload=None, headers=None, limit=12_000_000):
    request = Request(url, data=None if payload is None else json.dumps(payload).encode(),
                      headers={"User-Agent": "SJDE/1.0", "Content-Type": "application/json",
                               **(headers or {})})
    with build_opener(NoRedirect()).open(request, timeout=45) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Response exceeds size limit")
    return json.loads(data)


class Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        self.hidden += tag in {"script", "style"}

    def handle_endtag(self, tag):
        self.hidden = max(0, self.hidden - (tag in {"script", "style"}))

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def clean(value):
    parser = Text()
    parser.feed(html.unescape(value or ""))
    return " ".join(" ".join(parser.parts).split())


def secure_url(url):
    if not isinstance(url, str) or re.search(r"[\s\\]", url):
        return False
    try:
        parsed = urlsplit(url)
        return parsed.scheme == "https" and bool(parsed.hostname) and not (
            parsed.username or parsed.password or parsed.port)
    except ValueError:
        return False


def board_jobs(board, request=fetch_json):
    provider, slug = board["provider"], board["slug"]
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", slug):
        raise ValueError("Invalid board slug")
    rows = request(ENDPOINTS[provider].format(slug))
    if provider in {"greenhouse", "ashby"}:
        rows = rows["jobs"]
    verified = now()
    jobs = []
    for row in rows:
        if row.get("isListed") is False or row.get("closed") is True:
            continue
        if provider == "greenhouse":
            url, title = row.get("absolute_url"), row.get("title")
            content = clean(row.get("content"))
            location = (row.get("location") or {}).get("name")
            posted = row.get("first_published")
        elif provider == "ashby":
            url, title = row.get("applyUrl") or row.get("jobUrl"), row.get("title")
            content = clean(row.get("descriptionPlain") or row.get("descriptionHtml"))
            location, posted = row.get("location"), row.get("publishedAt")
        else:
            url, title = row.get("applyUrl") or row.get("hostedUrl"), row.get("text")
            parts = [row.get("descriptionPlain"), *(item.get("content") for item in row.get("lists", [])),
                     row.get("additionalPlain")]
            content = " ".join(clean(part) for part in parts if part)
            location = (row.get("categories") or {}).get("location")
            posted = row.get("createdAt")
            if isinstance(posted, (int, float)):
                posted = datetime.fromtimestamp(posted / 1000, timezone.utc).isoformat()
        if not secure_url(url) or not title or not content:
            continue
        jobs.append({
            "id": f"{provider}:{slug}:{row.get('id') or urlsplit(url).path}",
            "company": board["company"], "title": title, "application_url": url,
            "listing_url": next((link for link in (row.get("jobUrl"), row.get("hostedUrl"), url)
                                 if secure_url(link))),
            "description": content[:18000], "location": location or "UNKNOWN",
            "employment_type": row.get("employmentType") or (row.get("categories") or {}).get("commitment") or "UNKNOWN",
            "workplace_type": row.get("workplaceType") or ("Remote" if row.get("isRemote") is True else "UNKNOWN"),
            "compensation": (row.get("compensation") or {}).get("compensationTierSummary") or "UNKNOWN",
            "posting_date": posted or "UNKNOWN",
            "source_url": ENDPOINTS[provider].format(slug), "last_verified": verified,
            "availability": "ACTIVE",
            "international": board.get("international"), "staffing": board.get("staffing"),
        })
    return jobs


def discover(boards, interval=1, request=fetch_json):
    jobs, errors, seen = [], [], set()
    for index, board in enumerate(boards):
        if index:
            time.sleep(max(1, interval))
        try:
            rows = board_jobs(board, request)
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
            reason = f"HTTP {error.code}" if isinstance(error, HTTPError) else type(error).__name__
            errors.append({"board": board["slug"], "reason": reason})
            continue
        for job in rows:
            url = urlsplit(job["application_url"])
            content_hash = hashlib.sha256(job["description"].casefold().encode()).hexdigest()
            keys = {job["id"], (url.hostname, url.path.rstrip("/").removesuffix("/apply")),
                    (job["company"].casefold(), job["title"].casefold(), job["location"].casefold(), content_hash)}
            if not seen.intersection(keys):
                seen.update(keys)
                jobs.append(job)
    return jobs, errors


def find_url(jobs, url):
    if not secure_url(url):
        raise ValueError("Use an HTTPS listing URL")
    key = lambda value: (urlsplit(value).hostname, urlsplit(value).path.rstrip("/").removesuffix("/apply"))
    return [job for job in jobs if any(key(job[field]) == key(url)
                                       for field in ("application_url", "listing_url"))]
