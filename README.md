<p align="center"><img src="assets/banner.svg" alt="url-shortener-api" width="100%"></p>

[![CI](https://github.com/oyedelemartins480-lab/url-shortener-api/actions/workflows/ci.yml/badge.svg)](https://github.com/oyedelemartins480-lab/url-shortener-api/actions/workflows/ci.yml) ![Django 5.2+](https://img.shields.io/badge/Django%205.2%2B-60a5fa?style=flat&labelColor=0e131b) ![Python 3.12+](https://img.shields.io/badge/Python%203.12%2B-60a5fa?style=flat&labelColor=0e131b) ![JSON API](https://img.shields.io/badge/JSON%20API-60a5fa?style=flat&labelColor=0e131b) [![MIT](https://img.shields.io/badge/licence-MIT-8b98a9?style=flat)](LICENSE)

A link shortener is a weekend project until you ask a few questions. Two people want the same name. Two thousand people click in the same second. Someone shortens `javascript:`. This one has answers.

```console
$ curl -s localhost:8000/api/links/mars -H "Authorization: Bearer $(cat key)" | python -m json.tool
{
    "slug": "mars",
    "short_url": "http://127.0.0.1:8000/mars",
    "url": "https://wmars.live",
    "expires_at": null,
    "created_at": "2026-12-16T15:01:28.768Z",
    "clicks": {
        "total": 3,
        "by_day": {
            "2026-12-16": 3
        },
        "by_source": {
            "linkedin.com": 2,
            "direct": 1
        }
    }
}
```

## Run it

```bash
git clone https://github.com/oyedelemartins480-lab/url-shortener-api && cd url-shortener-api
pip install -r requirements.txt
export DEBUG=1                       # PowerShell: $env:DEBUG=1
python manage.py migrate
python manage.py create_key ada      # prints your key, once
python manage.py runserver
```

```bash
curl -X POST localhost:8000/api/links \
  -H "Authorization: Bearer sk_..." \
  -d '{"url": "https://example.com/a-very-long-address", "slug": "launch"}'
```

Then open `http://localhost:8000/launch`.

## API

| | | |
| --- | --- | --- |
| `POST` | `/api/links` | Create. `slug` and `expires_at` are optional |
| `GET` | `/api/links` | Yours, newest first, 50 at a time. Pass `next_before` back as `?before=` |
| `GET` | `/api/links/launch` | One link, with its clicks |
| `DELETE` | `/api/links/launch` | Remove it |
| `GET` | `/launch` | Follow it |

Errors all look the same, and name the field:

```json
{"error": {"message": "That name is taken", "field": "slug"}}
```

`400` bad input · `401` no key · `404` not found · `409` name taken · `410` expired

## Decisions, and why

**302, not 301.** "Moved permanently" sounds right for a redirect. But browsers remember a 301, so the second click never reaches the server. Stats stop counting and expiry stops working.

**Insert first, ask later.** Checking whether a name is free and then saving it leaves a gap for someone else. The database's unique constraint decides.

**Clicks are added inside the database.** `count = count + 1` in SQL is safe with any number of clicks at once. Doing the sum in Python loses some.

**No visitor data.** There's one row per link, day and website, with a number. No IP addresses, no cookies, and only the site name from the referrer, because a full address can hold private things. There is nothing to leak and no consent banner to write.

**Names you can read out.** Random names skip `0 O 1 l I`. Seven characters still give over a trillion combinations.

**Somebody else's link is a 404, not a 403.** "You're not allowed" would confirm it exists.

## Before making it public

Open shorteners get used to hide scam links. Keep keys for people you know, or check new addresses against a blocklist such as Google Safe Browsing. Add a rate limit, and move to Postgres.

```bash
DEBUG=1 python manage.py test
```

## Licence

MIT. See [LICENSE](LICENSE).

---

Built by [Martins Oyedele](https://wmars.live) in Lagos, Nigeria.
