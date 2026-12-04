"""Private author console. Uses existing purchase verification and token services."""

import hashlib
import uuid
from datetime import UTC, datetime
from functools import wraps

from cryptography.hazmat.primitives import serialization
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.views import LoginView, LogoutView
from django.core.cache import cache
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import Http404, HttpResponse, HttpResponseRedirect
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.decorators import method_decorator
from django.views.decorators.debug import sensitive_post_parameters
from django.views.decorators.http import require_GET, require_http_methods

from .crypto import _public_key, verify_license_token
from .exceptions import LicenseError
from .models import LicenseActivation, LicenseAuditEvent, LicenseProduct, LicenseRelease
from .portal_forms import (
    AuthorAuthenticationForm,
    ClientConfigForm,
    ProductForm,
    ReleaseForm,
    TokenForm,
)


def private_response(response):
    response["Cache-Control"] = "private, no-store"
    response["X-Robots-Tag"] = "noindex, nofollow"
    response["Content-Security-Policy"] = (
        "default-src 'none'; style-src 'self'; img-src 'self' data:; font-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
    )
    return response


def author_only(view):
    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if settings.LICENSE_SERVER_ROLE != "author":
            raise Http404
        if not request.user.is_authenticated:
            return redirect("licensing-portal:login")
        if not request.user.is_active or not request.user.is_superuser:
            raise PermissionDenied(
                "This console is restricted to the licence-server owner."
            )
        return private_response(view(request, *args, **kwargs))

    return wrapped


@method_decorator(sensitive_post_parameters(), name="dispatch")
class AuthorLoginView(LoginView):
    template_name = "licensing/login.html"
    authentication_form = AuthorAuthenticationForm

    def dispatch(self, request, *args, **kwargs):
        if settings.LICENSE_SERVER_ROLE != "author":
            raise Http404
        if request.method == "POST":
            identity = hashlib.sha256(
                request.META.get("REMOTE_ADDR", "").encode()
            ).hexdigest()
            key = "licensing:portal-login:" + identity
            if not cache.add(key, 1, 60):
                try:
                    attempts = cache.incr(key)
                except ValueError:
                    cache.set(key, 1, 60)
                    attempts = 1
                if attempts > 5:
                    response = render(
                        request,
                        self.template_name,
                        {"form": self.get_form(), "rate_limited": True},
                        status=429,
                    )
                    response["Retry-After"] = "60"
                    return private_response(response)
        return private_response(super().dispatch(request, *args, **kwargs))

    def get_success_url(self):
        return reverse("licensing-portal:home")


class AuthorLogoutView(LogoutView):
    next_page = "licensing-portal:login"

    def dispatch(self, request, *args, **kwargs):
        return private_response(super().dispatch(request, *args, **kwargs))


def public_key_text():
    return (
        _public_key()
        .public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
        )
        .decode()
    )


def record_id(value):
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError, AttributeError) as error:
        raise Http404 from error


@author_only
@require_GET
def public_key_download(request):
    try:
        value = public_key_text()
    except LicenseError:
        messages.error(
            request, "Run configure_license_author to initialize the author keys."
        )
        return redirect("licensing-portal:home")
    response = HttpResponse(value, content_type="application/x-pem-file")
    response["Content-Disposition"] = (
        'attachment; filename="animorax-author-public.pem"'
    )
    return response


@author_only
@require_http_methods(["GET", "POST"])
@sensitive_post_parameters("token")
def home(request):
    tabs = {
        "overview": "Overview",
        "products": "Products",
        "activations": "Activations",
        "releases": "Releases",
        "verify": "Token checker",
        "setup": "Client setup",
    }
    tab = request.GET.get("tab", "overview")
    if tab not in tabs:
        raise Http404
    edit_id = request.GET.get("edit", "")
    product = (
        get_object_or_404(LicenseProduct, pk=record_id(edit_id))
        if edit_id and tab == "products"
        else None
    )
    release = (
        get_object_or_404(LicenseRelease, pk=record_id(edit_id))
        if edit_id and tab == "releases"
        else None
    )
    product_form = ProductForm(
        instance=product,
        initial={
            "code": "animorax",
            "name": "AnimoraX",
            "current_version": settings.APP_VERSION,
            "maximum_production_activations": 1,
            "is_active": True,
        }
        if product is None
        else None,
    )
    release_form = ReleaseForm(
        instance=release,
        initial={
            "published_at": timezone.now(),
            "requires_active_support": True,
            "is_active": True,
        }
        if release is None
        else None,
    )
    server_url = settings.LICENSE_SERVER_URL or request.build_absolute_uri(
        reverse("licensing:activate")
    ).removesuffix("/activate/")
    config_form = ClientConfigForm(initial={"server_url": server_url})
    token_form = TokenForm()
    token_result = None
    action = request.POST.get("action") if request.method == "POST" else None
    if action == "save_product" and tab == "products":
        product_form = ProductForm(request.POST, instance=product)
        if product_form.is_valid():
            try:
                with transaction.atomic():
                    product_form.save()
            except IntegrityError:
                product_form.add_error(
                    None,
                    "A matching product already exists. Reload and review the registry.",
                )
            else:
                messages.success(request, "Product saved.")
                return HttpResponseRedirect(
                    reverse("licensing-portal:home") + "?tab=products"
                )
    elif action == "save_release" and tab == "releases":
        release_form = ReleaseForm(request.POST, instance=release)
        if release_form.is_valid():
            try:
                with transaction.atomic():
                    release_form.save()
            except IntegrityError:
                release_form.add_error(
                    None,
                    "This product version already exists. Reload and edit the release instead.",
                )
            else:
                messages.success(request, "Release metadata saved.")
                return HttpResponseRedirect(
                    reverse("licensing-portal:home") + "?tab=releases"
                )
    elif action == "revoke" and tab == "activations":
        if request.POST.get("confirm") != "yes":
            messages.error(
                request, "Confirm the selected activation before revoking it."
            )
        else:
            with transaction.atomic():
                activation = get_object_or_404(
                    LicenseActivation.objects.select_for_update(),
                    pk=record_id(request.POST.get("id")),
                )
                if activation.status == LicenseActivation.Status.ACTIVE:
                    activation.status = LicenseActivation.Status.REVOKED
                    activation.token_id = uuid.uuid4()
                    activation.deactivated_at = timezone.now()
                    activation.save(
                        update_fields=(
                            "status",
                            "token_id",
                            "deactivated_at",
                            "updated_at",
                        )
                    )
                    LicenseAuditEvent.objects.create(
                        action=LicenseAuditEvent.Action.DEACTIVATE,
                        activation=activation,
                        domain=activation.domain,
                        installation_id=activation.installation_id,
                        metadata={
                            "author_revoked": True,
                            "actor": str(request.user.pk),
                        },
                    )
            messages.success(
                request,
                "Activation revoked on the author server. Existing offline tokens remain subject to their signed validity window.",
            )
            return HttpResponseRedirect(
                reverse("licensing-portal:home") + "?tab=activations"
            )
    elif action == "client_config" and tab == "setup":
        config_form = ClientConfigForm(request.POST)
        if config_form.is_valid():
            try:
                key = public_key_text().strip().replace("\n", "\\n")
            except LicenseError:
                config_form.add_error(
                    None, "The author public key has not been initialized."
                )
            else:
                text = "# Public buyer configuration only. No author secrets are included.\n"
                text += (
                    "LICENSE_SERVER_ROLE=customer\nLICENSE_SERVER_URL="
                    + config_form.cleaned_data["server_url"]
                    + "\n"
                )
                text += (
                    "LICENSE_PRODUCT_CODE="
                    + settings.LICENSE_PRODUCT_CODE
                    + "\nLICENSE_ISSUER="
                    + settings.LICENSE_ISSUER
                    + "\n"
                )
                text += 'LICENSE_ED25519_PUBLIC_KEY="' + key + '"\n'
                response = HttpResponse(text, content_type="text/plain; charset=utf-8")
                response["Content-Disposition"] = (
                    'attachment; filename="animorax-client.env.example"'
                )
                return response
    elif action == "verify" and tab == "verify":
        token_form = TokenForm(request.POST)
        if token_form.is_valid():
            try:
                claims = verify_license_token(token_form.cleaned_data["token"])
                activation = LicenseActivation.objects.filter(
                    pk=claims.get("sub"),
                    token_id=claims.get("jti"),
                    status="active",
                    purchase__is_revoked=False,
                ).first()
                token_result = {
                    "domain": claims.get("domain"),
                    "product": claims.get("product"),
                    "installation": claims.get("installation_id"),
                    "mode": claims["validation_mode"],
                    "active": bool(activation),
                    "expires": datetime.fromtimestamp(
                        int(claims["grace_until"]), tz=UTC
                    ),
                }
                token_form = TokenForm()
            except (
                LicenseError,
                ValueError,
                TypeError,
                KeyError,
                OverflowError,
                ValidationError,
            ):
                token_form.add_error(
                    "token",
                    "The token is invalid, expired or cannot be verified with this author's public key.",
                )
    elif action:
        raise PermissionDenied("Invalid console action.")
    query = request.GET.get("q", "").strip()[:200]
    status_filter = request.GET.get("status", "")
    activations = LicenseActivation.objects.select_related("purchase__product")
    if query:
        activations = activations.filter(
            Q(domain__icontains=query)
            | Q(purchase__customer_email__icontains=query)
            | Q(purchase__buyer_username__icontains=query)
        )
    if status_filter in LicenseActivation.Status.values:
        activations = activations.filter(status=status_filter)
    key = ""
    fingerprint = "Not initialized"
    try:
        key = public_key_text()
        fingerprint = hashlib.sha256(
            _public_key().public_bytes(
                serialization.Encoding.DER,
                serialization.PublicFormat.SubjectPublicKeyInfo,
            )
        ).hexdigest()
    except LicenseError:
        pass
    statuses = [
        ("Signing key", bool(settings.LICENSE_ED25519_PRIVATE_KEY and key)),
        ("Envato author token", bool(settings.ENVATO_AUTHOR_TOKEN)),
        ("Owner demo key (optional)", bool(settings.LICENSE_OWNER_DEMO_KEY)),
        ("Purchase encryption", bool(settings.LICENSE_PURCHASE_ENCRYPTION_KEY)),
        ("Stable purchase hash", bool(settings.LICENSE_PURCHASE_HASH_KEY)),
        (
            "Envato product registered",
            LicenseProduct.objects.filter(is_active=True, envato_item_id__gt=0).exists(),
        ),
    ]
    return render(
        request,
        "licensing/portal.html",
        {
            "tab": tab,
            "tabs": tabs,
            "title": tabs[tab],
            "product_form": product_form,
            "release_form": release_form,
            "editing_product": product is not None,
            "editing_release": release is not None,
            "config_form": config_form,
            "token_form": token_form,
            "token_result": token_result,
            "products": LicenseProduct.objects.all(),
            "release_page": Paginator(
                LicenseRelease.objects.select_related("product").all(), 20
            ).get_page(request.GET.get("page")),
            "activation_page": Paginator(activations, 20).get_page(
                request.GET.get("page")
            ),
            "audit": LicenseAuditEvent.objects.all()[:8],
            "q": query,
            "status_filter": status_filter,
            "statuses": statuses,
            "public_key": key,
            "fingerprint": fingerprint,
            "stats": {
                "products": LicenseProduct.objects.count(),
                "active": LicenseActivation.objects.filter(status="active").count(),
                "installs": LicenseActivation.objects.count(),
                "releases": LicenseRelease.objects.filter(is_active=True).count(),
            },
            "version": settings.APP_VERSION,
            "grace_days": settings.LICENSE_GRACE_PERIOD_SECONDS // 86400,
        },
    )
