"""The rules, separate from HTTP."""
from __future__ import annotations

import re
from datetime import datetime, timedelta
from urllib.parse import urlsplit

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import URLValidator
from django.db import IntegrityError, transaction
from django.db.models import F, Sum
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from .models import ApiKey, DailyClicks, Link, random_slug

SLUG = re.compile(r"[A-Za-z0-9_-]{3,40}")
RESERVED = {"api", "admin", "static", "login", "robots-txt"}
_valid_url = URLValidator(schemes=["http", "https"])


class Problem(Exception):
    def __init__(self, field: str, message: str, status: int = 400):
        self.field, self.message, self.status = field, message, status


def clean_url(url) -> str:
    if not isinstance(url, str) or len(url) > 2000:
        raise Problem("url", "Send a web address of up to 2,000 characters")
    try:
        _valid_url(url)
    except ValidationError:
        # Also stops javascript: and data: links, which could run code in a browser.
        raise Problem("url", "That is not a valid http or https address") from None
    if urlsplit(url).hostname.rstrip(".") == urlsplit(settings.PUBLIC_URL).hostname.rstrip("."):
        raise Problem("url", "That is already one of our links")  # or two could point at each other for ever
    return url


def clean_expiry(value) -> datetime | None:
    if value is None:
        return None
    try:
        when = parse_datetime(value)
    except (TypeError, ValueError):
        when = None
    if when is None:
        raise Problem("expires_at", "Use a date and time like 2027-01-31T18:00:00+01:00")
    if timezone.is_naive(when):
        when = timezone.make_aware(when)
    if when <= timezone.now():
        raise Problem("expires_at", "That time has already passed")
    return when


def create_link(owner: ApiKey, url, slug=None, expires_at=None) -> Link:
    url, expires_at = clean_url(url), clean_expiry(expires_at)
    if slug is not None:
        if not isinstance(slug, str) or not SLUG.fullmatch(slug):
            raise Problem("slug", "Use 3 to 40 letters, digits, dashes or underscores")
        if slug.lower() in RESERVED:
            raise Problem("slug", "That name is reserved")

    # Don't ask "is it free?" first: someone could take it in between. Insert, and
    # let the unique constraint say no.
    for _ in range(1 if slug else 5):
        try:
            with transaction.atomic():
                return Link.objects.create(owner=owner, url=url, slug=slug or random_slug(), expires_at=expires_at)
        except IntegrityError:
            continue
    if slug:
        raise Problem("slug", "That name is taken", 409)
    raise RuntimeError("five random names in a row were taken; make SLUG_LENGTH longer")


def source_of(referrer: str) -> str:
    """Keep only the site name. The full address can contain private things."""
    try:
        host = urlsplit(referrer).hostname or ""
    except ValueError:
        host = ""
    return host.removeprefix("www.")[:100] or "direct"


def record_click(link: Link, referrer: str = "") -> None:
    row = {"link": link, "day": timezone.localdate(), "source": source_of(referrer)}
    # F() adds inside the database. Reading the count, adding one in Python and
    # saving it back would lose clicks that happen together.
    if not DailyClicks.objects.filter(**row).update(count=F("count") + 1):
        try:
            with transaction.atomic():
                DailyClicks.objects.create(**row, count=1)
        except IntegrityError:  # someone made the row a moment ago
            DailyClicks.objects.filter(**row).update(count=F("count") + 1)


def stats(link: Link, days: int = 30) -> dict:
    today = timezone.localdate()
    clicks = link.clicks.filter(day__gt=today - timedelta(days=days))
    by_day = dict(clicks.values_list("day").annotate(n=Sum("count")))
    return {
        "total": link.clicks.aggregate(n=Sum("count"))["n"] or 0,
        "by_day": {d.isoformat(): n for d, n in sorted(by_day.items())},
        "by_source": dict(clicks.values_list("source").annotate(n=Sum("count")).order_by("-n", "source")[:10]),
    }
