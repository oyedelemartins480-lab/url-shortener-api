import json
from datetime import timedelta
from unittest import mock

from django.test import TestCase
from django.utils import timezone

from . import services
from .models import ALPHABET, ApiKey, DailyClicks, Link


class Base(TestCase):
    def setUp(self):
        self.key, self.raw = ApiKey.issue("ada")

    def call(self, method, path, body=None, key=None):
        return self.client.generic(method, path, json.dumps(body) if isinstance(body, dict) else body or "",
                                   content_type="application/json", headers={"Authorization": f"Bearer {key or self.raw}"})

    def make(self, **body):
        return self.call("POST", "/api/links", {"url": "https://example.com/a?b=1#c", **body})


class ApiTests(Base):
    def test_create_and_follow(self):
        made = self.make()
        self.assertEqual(made.status_code, 201)
        slug = made.json()["slug"]
        self.assertTrue(len(slug) == 7 and set(slug) <= set(ALPHABET))
        response = self.client.get(f"/{slug}")
        self.assertEqual((response.status_code, response["Location"]), (302, "https://example.com/a?b=1#c"))

    def test_custom_name_can_be_taken_once(self):
        self.assertEqual(self.make(slug="my-cv").status_code, 201)
        again = self.make(slug="my-cv")
        self.assertEqual((again.status_code, again.json()["error"]["field"]), (409, "slug"))

    def test_bad_input_names_the_field(self):
        soon = (timezone.now() - timedelta(minutes=1)).isoformat()
        for field, body in [
            ("url", {"url": "javascript:alert(1)"}), ("url", {"url": "nope"}), ("url", {"url": None}), ("url", {"url": 5}),
            ("url", {"url": "http://127.0.0.1:8000/abc"}), ("url", {"url": "https://x.com/" + "a" * 2000}),
            ("slug", {"slug": "a b"}), ("slug", {"slug": "ab"}), ("slug", {"slug": "API"}), ("slug", {"slug": 7}),
            ("expires_at", {"expires_at": "tomorrow"}), ("expires_at", {"expires_at": soon}), ("expires_at", {"expires_at": 5}),
            ("expires_at", {"expires_at": "2027-13-45T00:00:00"}),
        ]:
            with self.subTest(body=body):
                r = self.make(**body)
                self.assertEqual((r.status_code, r.json()["error"].get("field")), (400, field))
        for raw in ("", "[]", "{bad"):
            self.assertEqual(self.call("POST", "/api/links", raw).status_code, 400)
        self.assertEqual(self.make(colour="red").status_code, 400)

    def test_key_is_required_and_not_stored(self):
        self.assertEqual(self.call("GET", "/api/links", key="wrong").status_code, 401)
        self.assertEqual(self.client.get("/api/links").status_code, 401)
        self.assertNotIn(self.raw, str(ApiKey.objects.values()))

    def test_other_peoples_links_look_missing(self):
        self.make(slug="mine")
        _, eve = ApiKey.issue("eve")
        for method in ("GET", "DELETE"):
            self.assertEqual(self.call(method, "/api/links/mine", key=eve).status_code, 404)
        self.assertEqual(self.call("GET", "/api/links", key=eve).json()["links"], [])
        self.assertTrue(Link.objects.filter(slug="mine").exists())

    def test_delete(self):
        self.make(slug="gone")
        self.assertEqual(self.call("DELETE", "/api/links/gone").status_code, 204)
        self.assertEqual(self.client.get("/gone").status_code, 404)

    def test_pages_cover_everything_once(self):
        Link.objects.bulk_create(Link(slug=f"s{i:03}", url="https://example.com", owner=self.key) for i in range(120))
        seen, before = [], None
        while True:
            page = self.call("GET", f"/api/links{f'?before={before}' if before else ''}").json()
            seen += [r["slug"] for r in page["links"]]
            before = page["next_before"]
            if before is None:
                break
        self.assertEqual(seen, [f"s{i:03}" for i in reversed(range(120))])

    def test_expired_link(self):
        self.make(slug="sale", expires_at=(timezone.now() + timedelta(hours=1)).isoformat())
        self.assertEqual(self.client.get("/sale").status_code, 302)
        Link.objects.update(expires_at=timezone.now())
        self.assertEqual(self.client.get("/sale").status_code, 410)

    def test_random_names_retry_on_a_clash(self):
        self.make(slug="clashed")
        with mock.patch("links.services.random_slug", side_effect=["clashed", "fresh77"]):
            self.assertEqual(self.make().json()["slug"], "fresh77")


class StatsTests(Base):
    def test_counts_by_day_and_source(self):
        self.make(slug="post")
        for referrer in ("https://www.x.com/some/private/path?token=1", "https://x.com/", "", "http://[bad"):
            self.client.get("/post", headers={"Referer": referrer})
        self.client.head("/post")
        with mock.patch("links.services.timezone.localdate", return_value=timezone.localdate() - timedelta(days=3)):
            services.record_click(Link.objects.get())
        clicks = self.call("GET", "/api/links/post").json()["clicks"]
        self.assertEqual(clicks["total"], 5)
        self.assertEqual(clicks["by_source"], {"direct": 3, "x.com": 2})
        self.assertEqual(sorted(clicks["by_day"].values()), [1, 4])

    def test_nothing_private_is_kept(self):
        self.make(slug="post")
        self.client.get("/post", headers={"Referer": "https://x.com/dm/secret"}, REMOTE_ADDR="10.1.2.3")
        stored = str(list(DailyClicks.objects.values()))
        self.assertNotIn("secret", stored)
        self.assertNotIn("10.1.2.3", stored)


class OwnHostTests(Base):
    def test_trailing_dot_does_not_get_round_the_own_link_check(self):
        with self.settings(PUBLIC_URL="https://sho.rt"):
            self.assertEqual(self.make(url="https://sho.rt./abc").status_code, 400)
