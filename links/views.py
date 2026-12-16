"""HTTP in, JSON out."""
import json
from functools import wraps

from django.conf import settings
from django.http import HttpResponse, HttpResponseRedirect, JsonResponse
from django.views.decorators.http import require_http_methods

from . import services
from .models import ApiKey, Link


def error(status: int, message: str, field: str | None = None) -> JsonResponse:
    return JsonResponse({"error": {"message": message, **({"field": field} if field else {})}}, status=status)


def api(view):
    """Check the key, read the body, turn problems into JSON."""
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        scheme, _, raw = request.headers.get("Authorization", "").partition(" ")
        key = ApiKey.objects.filter(digest=ApiKey.hash(raw.strip())).first() if scheme.lower() == "bearer" else None
        if key is None:
            return error(401, "Send your key as: Authorization: Bearer sk_...")
        request.key, request.data = key, {}
        if request.method == "POST":
            try:
                request.data = json.loads(request.body)
            except ValueError:
                request.data = None
            if not isinstance(request.data, dict):
                return error(400, "The body must be a JSON object")
        try:
            return view(request, *args, **kwargs)
        except services.Problem as p:
            return error(p.status, p.message, p.field)
    return wrapper


def as_json(link: Link) -> dict:
    return {"slug": link.slug, "short_url": f"{settings.PUBLIC_URL}/{link.slug}", "url": link.url,
            "expires_at": link.expires_at, "created_at": link.created_at}


@require_http_methods(["GET", "POST"])
@api
def links(request):
    if request.method == "POST":
        unknown = set(request.data) - {"url", "slug", "expires_at"}
        if unknown:
            return error(400, f"Unknown field: {sorted(unknown)[0]}")
        link = services.create_link(request.key, **{"url": None, **request.data})
        return JsonResponse(as_json(link), status=201)

    # Page by id, not by number. New links can't push old ones onto the next page.
    try:
        before = int(request.GET["before"]) if "before" in request.GET else None
    except ValueError:
        return error(400, "before must be a number", "before")
    found = request.key.links.order_by("-id")
    rows = list((found.filter(id__lt=before) if before is not None else found)[:51])
    return JsonResponse({"links": [as_json(r) for r in rows[:50]], "next_before": rows[49].id if len(rows) > 50 else None})


@require_http_methods(["GET", "DELETE"])
@api
def link(request, slug):
    # Filtering by owner means another person's link looks the same as a missing one.
    found = request.key.links.filter(slug=slug).first()
    if found is None:
        return error(404, "No link with that name")
    if request.method == "DELETE":
        found.delete()
        return HttpResponse(status=204)
    return JsonResponse({**as_json(found), "clicks": services.stats(found)})


@require_http_methods(["GET", "HEAD"])
def follow(request, slug):
    found = Link.objects.filter(slug=slug).first()
    if found is None:
        return error(404, "No link with that name")
    if found.expired:
        return error(410, "This link has expired")
    if request.method == "GET":  # chat apps send HEAD to build previews; nobody clicked
        services.record_click(found, request.headers.get("Referer", ""))
    # 302, not 301. Browsers remember a 301 for ever, so later clicks would never
    # reach us and an expired link would carry on working.
    response = HttpResponseRedirect(found.url)
    response["Cache-Control"] = "private, no-store"
    response["Referrer-Policy"] = "no-referrer-when-downgrade"
    return response
