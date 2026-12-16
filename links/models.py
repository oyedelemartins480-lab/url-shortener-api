import hashlib
import secrets

from django.db import models
from django.utils import timezone

# No 0/O, 1/l/I: people read short links out loud and copy them from posters.
ALPHABET = "23456789abcdefghijkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ"
SLUG_LENGTH = 7


def random_slug() -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(SLUG_LENGTH))


class ApiKey(models.Model):
    """Only a hash is stored. The key is shown once, when it is made."""

    name = models.CharField(max_length=80)
    digest = models.CharField(max_length=64, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    @staticmethod
    def hash(raw: str) -> str:
        return hashlib.sha256(raw.encode()).hexdigest()

    @classmethod
    def issue(cls, name: str) -> tuple["ApiKey", str]:
        raw = f"sk_{secrets.token_urlsafe(32)}"
        return cls.objects.create(name=name, digest=cls.hash(raw)), raw


class Link(models.Model):
    slug = models.CharField(max_length=40, unique=True)
    url = models.URLField(max_length=2000)
    owner = models.ForeignKey(ApiKey, on_delete=models.CASCADE, related_name="links")
    expires_at = models.DateTimeField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    @property
    def expired(self) -> bool:
        return self.expires_at is not None and self.expires_at <= timezone.now()


class DailyClicks(models.Model):
    """One row per link, day and source, with a count. No row per visitor, so there
    is nothing personal to leak and the table stays small."""

    link = models.ForeignKey(Link, on_delete=models.CASCADE, related_name="clicks")
    day = models.DateField()
    source = models.CharField(max_length=100)
    count = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["link", "day", "source"], name="one_row_per_day_and_source")]
