"""Public buyer manuals. Only explicit documentation pages can be rendered."""

from django.http import Http404
from django.shortcuts import render
from django.views.decorators.http import require_safe

PAGES = frozenset(
    {
        "index",
        "mobile-setup",
        "firebase-mobile",
        "android-publishing",
        "ios-publishing",
        "release-checklist",
        "installation",
        "installer-guide",
        "setup-key",
        "configuration",
        "admin-guide",
        "seller-guide",
        "customer-guide",
        "theme-customization",
        "payment-setup",
        "shipping-setup",
        "storage-guide",
        "database-guide",
        "api-reference",
        "deployment",
        "docker-guide",
        "troubleshooting",
        "credits",
        "licence-activation",
        "integrations",
        "environment-reference",
        "ai-setup",
        "smtp-setup",
        "firebase-setup",
        "otp-setup",
        "social-login",
        "recaptcha-setup",
        "maintenance",
    }
)


@require_safe
def guide(request, page="index"):
    if page not in PAGES:
        raise Http404
    # No login, licence, database, session or Redis lookup is needed for a manual.
    response = render(request, f"licensing/documentation/{page}.html", {"doc_page": page})
    response["Cache-Control"] = "public, max-age=300"
    response["Content-Security-Policy"] = (
        "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
        "font-src 'self'; object-src 'none'; base-uri 'none'; "
        "form-action 'none'; frame-ancestors 'none'"
    )
    return response
