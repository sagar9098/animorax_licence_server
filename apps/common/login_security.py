"""Shared, fail-closed protection for both author sign-in entry points."""

import hashlib
import logging

from django.conf import settings
from django.core.cache import cache
from django.core.exceptions import RequestDataTooBig
from django.http import HttpResponse
from django.utils.deprecation import MiddlewareMixin

logger = logging.getLogger(__name__)
LOGIN_VIEWS = {"licensing-portal:login", "admin:login"}
LOGIN_CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
    "font-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
)


def _consume(key, limit, timeout):
    # add/incr are atomic in Redis. Retry if a counter expires between them;
    # never overwrite another request's freshly created counter with set().
    for _ in range(3):
        if cache.add(key, 1, timeout):
            return False
        try:
            return cache.incr(key) > limit
        except ValueError:
            continue
    raise RuntimeError("Sign-in counter could not be acquired")


def _reply(message, status, retry_after=None):
    response = HttpResponse(
        message, status=status, content_type="text/plain; charset=utf-8"
    )
    if retry_after is not None:
        response["Retry-After"] = str(retry_after)
    return response


class AuthorLoginSecurityMiddleware(MiddlewareMixin):
    """Run after CSRF middleware, before authentication/password hashing."""

    def process_view(self, request, view_func, view_args, view_kwargs):
        match = request.resolver_match
        if not match or match.view_name not in LOGIN_VIEWS or request.method != "POST":
            return None
        try:
            if int(request.META.get("CONTENT_LENGTH") or 0) > 16 * 1024:
                return _reply("Sign-in request is too large.", 400)
            # CSRF may already have consumed a multipart stream. Inspect the
            # parsed fields, never re-read request.body after CSRF validation.
            if (
                request.FILES
                or sum(
                    len(key) + sum(len(value) for value in values)
                    for key, values in request.POST.lists()
                )
                > 16 * 1024
            ):
                return _reply("Sign-in request is too large.", 400)
            usernames = request.POST.getlist("username")
            passwords = request.POST.getlist("password")
        except (RequestDataTooBig, ValueError):
            return _reply("Sign-in request is too large.", 400)
        if (
            len(usernames) != 1
            or len(passwords) != 1
            or len(usernames[0]) > 254
            or len(passwords[0]) > 1024
        ):
            return _reply("Invalid sign-in request.", 400)

        # Never accept a client-supplied X-Forwarded-For as a trusted identity.
        # Both login routes share the buckets, so switching routes cannot reset them.
        ip = hashlib.sha256(
            request.META.get("REMOTE_ADDR", "unknown").encode()
        ).hexdigest()
        account = hashlib.sha256(usernames[0].strip().casefold().encode()).hexdigest()
        try:
            if _consume("author-login:ip:" + ip, settings.AUTHOR_LOGIN_IP_ATTEMPTS, 60):
                return _reply(
                    "Too many sign-in attempts. Try again in one minute.", 429, 60
                )
            if _consume("author-login:account:" + account, 10, 300):
                return _reply(
                    "Too many sign-in attempts. Try again in five minutes.", 429, 300
                )
        except Exception:
            # A Redis outage must neither bypass the limiter nor expose a traceback.
            # Never log the request body, username, password or Redis URL.
            logger.error("Author sign-in unavailable: shared rate-limit store failed")
            return _reply(
                "Sign-in is temporarily unavailable. Please try again shortly.", 503, 30
            )
        return None

    def process_response(self, request, response):
        match = getattr(request, "resolver_match", None)
        if match and match.view_name in LOGIN_VIEWS:
            response["Cache-Control"] = "private, no-store"
            response["X-Robots-Tag"] = "noindex, nofollow"
            response["Content-Security-Policy"] = LOGIN_CSP
        return response
