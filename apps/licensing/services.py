import uuid
from datetime import timedelta

from django.conf import settings
from django.core import signing
from django.db import transaction
from django.utils import timezone

from .crypto import (
    decrypt_purchase_code,
    encrypt_purchase_code,
    issue_license_token,
    normalize_purchase_code,
    purchase_code_hash,
    verify_license_token,
)
from .domains import normalize_domain, validate_staging_domain
from .exceptions import (
    LicenseConfigurationError,
    LicenseEntitlementError,
    LicenseError,
    LicenseTokenError,
    LicenseVerificationError,
)
from .models import (
    LicenceEmailDelivery,
    LicenseActivation,
    LicenseAuditEvent,
    LicenseProduct,
    LicensePurchase,
    LicenseRelease,
    SellingPlatform,
)
from .owner_demo import is_owner_demo_key, require_active_demo, require_demo_product
from .providers import GumroadSaleVerifier, get_sale_verifier
from .purchase_codes import valid_purchase_code


def _audit(
    action,
    activation=None,
    ip=None,
    safe_code="",
    metadata=None,
    **fields,
):
    LicenseAuditEvent.objects.create(
        action=action,
        activation=activation,
        domain=fields.get("domain", activation.domain if activation else ""),
        installation_id=fields.get(
            "installation_id",
            activation.installation_id if activation else None,
        ),
        safe_code=safe_code,
        requested_ip=ip,
        metadata=metadata or {},
    )


def _safe_code(value):
    clean = value.strip()
    return f"…{clean[-6:]}" if len(clean) >= 6 else "redacted"


def record_rejection(
    *, purchase_code, domain="", installation_id=None, ip=None, error=None
):
    _audit(
        LicenseAuditEvent.Action.REJECT,
        ip=ip,
        safe_code=_safe_code(purchase_code),
        domain=(domain or "")[:253],
        installation_id=installation_id,
        metadata={"reason": type(error).__name__ if error else "rejected"},
    )


@transaction.atomic
def activate_license(
    *,
    product_code,
    purchase_code,
    customer_email,
    domain,
    installation_id,
    app_version,
    environment,
    ip=None,
    verifier=None,
    platform_code="envato",
):
    product = (
        LicenseProduct.objects.select_for_update()
        .filter(code=product_code, is_active=True)
        .first()
    )
    safe_code = _safe_code(purchase_code)
    if not product:
        _audit(LicenseAuditEvent.Action.REJECT, ip=ip, safe_code=safe_code)
        raise LicenseVerificationError("The product is not available for activation.")
    normalized = normalize_domain(domain, environment=environment)
    purchase_code = normalize_purchase_code(purchase_code)
    if not valid_purchase_code(purchase_code, platform_code):
        raise LicenseVerificationError("Enter a valid licence code for the selected platform.")
    now = timezone.now()
    digest = purchase_code_hash(purchase_code)
    issued = LicensePurchase.objects.select_for_update().select_related("platform").filter(purchase_code_hash=digest, verification_source=LicensePurchase.VerificationSource.ISSUED).first()
    if issued:
        if issued.is_revoked or issued.product_id != product.id or not issued.platform or not issued.platform.is_active or issued.platform.code != platform_code or issued.customer_email.casefold() != customer_email.casefold():
            raise LicenseVerificationError("The licence, platform, product or buyer email does not match.")
        source = LicensePurchase.VerificationSource.ISSUED
        buyer_username, license_type = issued.buyer_username, issued.license_type
        purchased_at, supported_until = issued.purchased_at, issued.supported_until
    elif platform_code == "gumroad":
        platform = SellingPlatform.objects.filter(code="gumroad", is_active=True).first()
        if not platform:
            raise LicenseVerificationError("Gumroad purchases are not enabled.")
        sale = (verifier or GumroadSaleVerifier()).verify(
            purchase_code,
            product_id=product.gumroad_product_id,
            customer_email=customer_email,
        )
        source = LicensePurchase.VerificationSource.GUMROAD
        buyer_username, license_type = "Gumroad buyer", "Gumroad licence"
        purchased_at, supported_until = sale.purchased_at, None
    elif platform_code != "envato":
        raise LicenseVerificationError("No issued licence matches this purchase platform.")
    elif is_owner_demo_key(purchase_code):
        require_demo_product(product)
        source = LicensePurchase.VerificationSource.OWNER_DEMO
        buyer_username = "Owner demo"
        license_type = "Owner demo grant"
        purchased_at = now
        supported_until = None
    else:
        if LicensePurchase.objects.filter(
            purchase_code_hash=digest,
            verification_source=LicensePurchase.VerificationSource.OWNER_DEMO,
        ).exists():
            raise LicenseEntitlementError("This owner demo grant is no longer enabled.")
        if not product.envato_item_id:
            raise LicenseConfigurationError(
                "Register this product's real Envato item ID first."
            )
        sale = (verifier or get_sale_verifier()).verify(purchase_code)
        if sale.item_id != product.envato_item_id:
            _audit(
                LicenseAuditEvent.Action.REJECT,
                ip=ip,
                safe_code=safe_code,
                domain=normalized,
                metadata={"reason": "item_mismatch"},
            )
            raise LicenseVerificationError("The purchase code is for a different item.")
        source = LicensePurchase.VerificationSource.ENVATO
        buyer_username = sale.buyer_username
        license_type = sale.license_type
        purchased_at = sale.purchased_at
        supported_until = sale.supported_until
    purchase, created = LicensePurchase.objects.select_for_update().get_or_create(
        purchase_code_hash=digest,
        defaults={
            "product": product,
            "encrypted_purchase_code": encrypt_purchase_code(purchase_code),
            "buyer_username": buyer_username,
            "customer_email": customer_email,
            "license_type": license_type,
            "domain_limit": 1 if source == LicensePurchase.VerificationSource.ENVATO else (
                product.maximum_production_activations if product.maximum_production_activations in (1, 3, 10) else 1
            ),
            "verification_source": source,
            "purchased_at": purchased_at,
            "supported_until": supported_until,
            "last_verified_at": now,
            "platform": (
                platform if source == LicensePurchase.VerificationSource.GUMROAD else None
            ),
            "order_reference": (
                sale.order_reference
                if source == LicensePurchase.VerificationSource.GUMROAD else ""
            ),
            "expires_at": (
                purchased_at + timedelta(days=product.licence_validity_days)
                if product.licence_validity_days else None
            ),
            "provider_expires_at": (
                sale.expires_at if source == LicensePurchase.VerificationSource.GUMROAD else None
            ),
        },
    )
    if (
        purchase.product_id != product.id
        or purchase.is_revoked
        or purchase.verification_source != source
    ):
        raise LicenseVerificationError("The purchase is not eligible for activation.")
    if not created:
        if source == LicensePurchase.VerificationSource.GUMROAD:
            purchase.provider_expires_at = sale.expires_at
        purchase.customer_email = customer_email
        purchase.buyer_username = buyer_username
        purchase.license_type = license_type
        purchase.supported_until = supported_until
        purchase.last_verified_at = now
        purchase.save(
            update_fields=(
                "customer_email",
                "buyer_username",
                "license_type",
                "supported_until",
                "last_verified_at",
                "updated_at",
                "provider_expires_at",
            )
        )
    _require_unexpired(purchase)
    installation_id = uuid.UUID(str(installation_id))
    if purchase.activations.filter(installation_id=installation_id, status=LicenseActivation.Status.ACTIVE).exclude(environment=environment).exists():
        raise LicenseEntitlementError("Deactivate this installation before changing its environment.")
    existing = purchase.activations.filter(
        installation_id=installation_id,
        domain=normalized,
        environment=environment,
        status=LicenseActivation.Status.ACTIVE,
    ).first()
    if existing:
        existing.app_version = app_version
        existing.last_validated_at = now
        existing.grace_expires_at = now + timedelta(
            seconds=settings.LICENSE_GRACE_PERIOD_SECONDS
        )
        existing.token_id = uuid.uuid4()
        existing.save()
        _audit(
            LicenseAuditEvent.Action.ACTIVATE,
            existing,
            ip,
            safe_code,
            metadata={"idempotent": True, "verification_source": source},
        )
        return existing, issue_license_token(existing), False
    active = purchase.activations.filter(status=LicenseActivation.Status.ACTIVE)
    if environment == LicenseActivation.Environment.PRODUCTION:
        _make_room_for_activation(purchase, normalized, installation_id, ip=ip)
    else:
        production_domains = list(
            active.filter(
                environment=LicenseActivation.Environment.PRODUCTION
            ).values_list("domain", flat=True)
        )
        if not production_domains:
            raise LicenseEntitlementError(
                "Activate the production domain before staging."
            )
        if not any(
            _staging_domain_matches(normalized, production_domain)
            for production_domain in production_domains
        ):
            raise LicenseVerificationError(
                "Staging must use a stage/dev/test subdomain of an active "
                "production domain."
            )
    activation = LicenseActivation.objects.create(
        purchase=purchase,
        installation_id=installation_id,
        domain=normalized,
        environment=environment,
        app_version=app_version,
        last_validated_at=now,
        grace_expires_at=now + timedelta(seconds=settings.LICENSE_GRACE_PERIOD_SECONDS),
    )
    _audit(
        LicenseAuditEvent.Action.ACTIVATE,
        activation,
        ip,
        safe_code,
        metadata={"verification_source": source},
    )
    return activation, issue_license_token(activation), True


def _make_room_for_activation(purchase, domain, installation_id, *, ip=None):
    """Called under the product/purchase transaction lock; one live install per domain."""
    active = purchase.activations.filter(status=LicenseActivation.Status.ACTIVE)
    production = list(active.filter(environment=LicenseActivation.Environment.PRODUCTION).order_by("activated_at", "pk"))
    replaced = [row for row in production if row.domain == domain or row.installation_id == installation_id]
    remaining = [row for row in production if row not in replaced]
    overflow = max(0, len(remaining) - purchase.effective_domain_limit + 1)
    replaced.extend(remaining[:overflow])
    now = timezone.now()
    for row in replaced:
        row.status = LicenseActivation.Status.DEACTIVATED
        row.deactivated_at = now
        row.save(update_fields=("status", "deactivated_at", "updated_at"))
        _audit(LicenseAuditEvent.Action.DEACTIVATE, row, ip, metadata={"reason": "replaced_by_new_activation", "replacement_domain": domain})
        # A staging token must not outlive the production installation it belongs to.
        _deactivate_staging(purchase, row.domain, now, ip=ip)


def _deactivate_staging(purchase, production_domain, now, *, ip=None):
    for staging in purchase.activations.filter(status=LicenseActivation.Status.ACTIVE, environment=LicenseActivation.Environment.STAGING):
        if _staging_domain_matches(staging.domain, production_domain):
            staging.status = LicenseActivation.Status.DEACTIVATED
            staging.deactivated_at = now
            staging.save(update_fields=("status", "deactivated_at", "updated_at"))
            _audit(LicenseAuditEvent.Action.DEACTIVATE, staging, ip, metadata={"reason": "production_replaced"})


def _staging_domain_matches(domain, production_domain):
    try:
        validate_staging_domain(domain, production_domain)
    except LicenseVerificationError:
        return False
    return True


def _active_activation(
    token, *, domain, installation_id, lock=False, allow_disabled_demo=False
):
    normalized = normalize_domain(domain)
    payload = verify_license_token(
        token,
        domain=normalized,
        installation_id=installation_id,
    )
    queryset = LicenseActivation.objects.select_related("purchase__product")
    if lock:
        queryset = queryset.select_for_update()
    activation = (
        queryset
        .filter(
            id=payload["sub"],
            token_id=payload["jti"],
            status=LicenseActivation.Status.ACTIVE,
            purchase__is_revoked=False,
        )
        .first()
    )
    if not activation:
        raise LicenseTokenError("The license token is no longer active.")
    if not allow_disabled_demo:
        if not activation.purchase.product.is_active:
            raise LicenseEntitlementError("This product is disabled.")
        if activation.environment == LicenseActivation.Environment.STAGING:
            production_domains = activation.purchase.activations.filter(
                status=LicenseActivation.Status.ACTIVE,
                environment=LicenseActivation.Environment.PRODUCTION,
            ).values_list("domain", flat=True)
            if not any(_staging_domain_matches(activation.domain, value) for value in production_domains):
                raise LicenseEntitlementError("This staging installation no longer has an active production domain.")
        require_active_demo(activation.purchase)
        if activation.purchase.platform_id and not activation.purchase.platform.is_active:
            raise LicenseEntitlementError("This purchase platform is disabled.")
        _refresh_gumroad_entitlement(activation.purchase)
        _require_unexpired(activation.purchase)
    return activation, payload


def _refresh_gumroad_entitlement(purchase):
    if purchase.verification_source != LicensePurchase.VerificationSource.GUMROAD:
        return
    now = timezone.now()
    provider_expired = purchase.provider_expires_at and purchase.provider_expires_at <= now
    if not provider_expired and purchase.last_verified_at and now - purchase.last_verified_at < timedelta(minutes=10):
        return
    # Provider outages cannot mint a fresh token. The existing client grace policy remains unchanged.
    sale = GumroadSaleVerifier().verify(
        decrypt_purchase_code(purchase.encrypted_purchase_code),
        product_id=purchase.product.gumroad_product_id,
        customer_email=purchase.customer_email,
    )
    purchase.last_verified_at = now
    purchase.provider_expires_at = sale.expires_at
    purchase.save(update_fields=("last_verified_at", "provider_expires_at", "updated_at"))


def _require_unexpired(purchase):
    if purchase.effective_expiry and purchase.effective_expiry <= timezone.now():
        raise LicenseEntitlementError("This licence has expired. Contact the seller to renew it.")


@transaction.atomic
def issue_purchase(*, product, platform, customer_email, order_reference, actor, supported_until=None, expires_at=None, domain_limit=1):
    if settings.LICENSE_SERVER_ROLE != "author" or not actor.is_superuser or not product.is_active or not platform.is_active or platform.code == "envato":
        raise LicenseEntitlementError("Only an author may issue licences for an active non-Envato platform.")
    code = str(uuid.uuid4())
    if domain_limit not in (1, 3, 10):
        raise LicenseEntitlementError("Choose a 1, 3 or 10 domain licence.")
    now = timezone.now()
    if expires_at and expires_at <= now:
        raise LicenseEntitlementError("Choose an expiry in the future.")
    if expires_at is None and product.licence_validity_days:
        expires_at = now + timedelta(days=product.licence_validity_days)
    purchase = LicensePurchase.objects.create(
        product=product, platform=platform, customer_email=customer_email,
        order_reference=order_reference, purchase_code_hash=purchase_code_hash(code),
        encrypted_purchase_code=encrypt_purchase_code(code), license_type="Standard",
        domain_limit=domain_limit,
        verification_source=LicensePurchase.VerificationSource.ISSUED,
        purchased_at=now, last_verified_at=now, supported_until=supported_until,
        expires_at=expires_at,
    )
    _audit(LicenseAuditEvent.Action.ACTIVATE, metadata={"operation": "issue_purchase", "purchase_id": str(purchase.pk), "platform": platform.code, "actor_id": str(actor.pk)})
    delivery = LicenceEmailDelivery.objects.create(purchase_id=purchase.pk)
    from .licence_mail import deliver_licence
    transaction.on_commit(lambda: deliver_licence(delivery.pk), robust=True)
    return purchase, code


@transaction.atomic
def validate_license(*, token, domain, installation_id, app_version, ip=None):
    activation, _ = _active_activation(
        token,
        domain=domain,
        installation_id=installation_id,
        lock=True,
    )
    now = timezone.now()
    activation.app_version = app_version
    activation.last_validated_at = now
    activation.grace_expires_at = now + timedelta(
        seconds=settings.LICENSE_GRACE_PERIOD_SECONDS
    )
    activation.token_id = uuid.uuid4()
    activation.save()
    _audit(LicenseAuditEvent.Action.VALIDATE, activation, ip)
    return activation, issue_license_token(activation)


@transaction.atomic
def deactivate_license(*, token, domain, installation_id, ip=None):
    activation, _ = _active_activation(
        token,
        domain=domain,
        installation_id=installation_id,
        lock=True,
        allow_disabled_demo=True,
    )
    activation.status = LicenseActivation.Status.DEACTIVATED
    activation.deactivated_at = timezone.now()
    activation.save(update_fields=("status", "deactivated_at", "updated_at"))
    if activation.environment == LicenseActivation.Environment.PRODUCTION:
        _deactivate_staging(activation.purchase, activation.domain, activation.deactivated_at, ip=ip)
    _audit(LicenseAuditEvent.Action.DEACTIVATE, activation, ip)
    return activation


@transaction.atomic
def transfer_license(
    *,
    token,
    domain,
    installation_id,
    new_domain,
    new_installation_id,
    app_version,
    ip=None,
):
    # Use the same lock order as activation so concurrent transfers cannot exceed a plan.
    locked_product = LicenseProduct.objects.select_for_update().filter(
        purchases__activations__id=verify_license_token(
            token, domain=normalize_domain(domain), installation_id=installation_id
        )["sub"]
    ).first()
    if not locked_product:
        raise LicenseTokenError("The license token is no longer active.")
    old, _ = _active_activation(
        token,
        domain=domain,
        installation_id=installation_id,
        lock=True,
    )
    if old.environment != LicenseActivation.Environment.PRODUCTION:
        raise LicenseEntitlementError("Only production activations can transfer.")
    normalized = normalize_domain(new_domain)
    new_installation_id = uuid.UUID(str(new_installation_id))
    if old.purchase.activations.filter(installation_id=new_installation_id, status=LicenseActivation.Status.ACTIVE, environment=LicenseActivation.Environment.STAGING).exists():
        raise LicenseEntitlementError("Deactivate the target staging installation before transferring production to it.")
    old.status = LicenseActivation.Status.TRANSFERRED
    old.deactivated_at = timezone.now()
    old.save(update_fields=("status", "deactivated_at", "updated_at"))
    _deactivate_staging(old.purchase, old.domain, old.deactivated_at, ip=ip)
    _make_room_for_activation(old.purchase, normalized, new_installation_id, ip=ip)
    now = timezone.now()
    replacement = LicenseActivation.objects.create(
        purchase=old.purchase,
        domain=normalized,
        installation_id=new_installation_id,
        environment=old.environment,
        app_version=app_version,
        last_validated_at=now,
        grace_expires_at=now + timedelta(seconds=settings.LICENSE_GRACE_PERIOD_SECONDS),
    )
    _audit(
        LicenseAuditEvent.Action.TRANSFER,
        replacement,
        ip,
        metadata={"from_activation_id": str(old.id)},
    )
    return replacement, issue_license_token(replacement)


def _version_key(value):
    parts = []
    for part in value.replace("-", ".").split("."):
        try:
            parts.append((0, int(part)))
        except ValueError:
            parts.append((1, part.casefold()))
    return tuple(parts)


def _supported_for(purchase, release):
    return not release.requires_active_support or (
        purchase.supported_until is not None
        and purchase.supported_until >= release.published_at
    )


def refresh_support_window(purchase, *, verifier=None):
    """Pick up support renewals bought on CodeCanyon after activation.

    Envato is consulted at most once per LICENSE_SUPPORT_REFRESH_SECONDS per
    purchase. Envato outages keep the stored window instead of failing.
    """
    if purchase.verification_source != LicensePurchase.VerificationSource.ENVATO:
        return purchase
    now = timezone.now()
    interval = timedelta(seconds=settings.LICENSE_SUPPORT_REFRESH_SECONDS)
    if purchase.last_verified_at and now - purchase.last_verified_at < interval:
        return purchase
    try:
        sale = (verifier or get_sale_verifier()).verify(
            decrypt_purchase_code(purchase.encrypted_purchase_code)
        )
    except LicenseError:
        return purchase
    if sale.item_id != purchase.product.envato_item_id:
        return purchase
    purchase.supported_until = sale.supported_until
    purchase.license_type = sale.license_type
    purchase.last_verified_at = now
    purchase.save(
        update_fields=(
            "supported_until",
            "license_type",
            "last_verified_at",
            "updated_at",
        )
    )
    return purchase


def _release_for_purchase(release, purchase):
    platform = "envato" if purchase.verification_source in {LicensePurchase.VerificationSource.ENVATO, LicensePurchase.VerificationSource.OWNER_DEMO} else (purchase.platform.code if purchase.platform_id else purchase.verification_source)
    return platform in release.target_platforms and release.published_at <= timezone.now()


def check_release(
    *,
    token,
    domain,
    installation_id,
    current_version,
    ip=None,
    verifier=None,
):
    activation, _ = _active_activation(
        token,
        domain=domain,
        installation_id=installation_id,
    )
    releases = list(
        LicenseRelease.objects.filter(
            product=activation.purchase.product,
            is_active=True,
        )
    )
    newer = [
        release
        for release in releases
        if _version_key(release.version) > _version_key(current_version)
        and _release_for_purchase(release, activation.purchase)
    ]
    purchase = activation.purchase
    if newer and not any(_supported_for(purchase, item) for item in newer):
        purchase = refresh_support_window(purchase, verifier=verifier)
    eligible = [release for release in newer if _supported_for(purchase, release)]
    release = max(
        eligible,
        key=lambda item: _version_key(item.version),
        default=None,
    )
    _audit(
        LicenseAuditEvent.Action.RELEASE_CHECK,
        activation,
        ip,
        metadata={"update_available": bool(release)},
    )
    if not release:
        return None, None
    if not release.download_url:
        return release, None
    signed = signing.dumps(
        {
            "activation": str(activation.id),
            "release": str(release.id),
        },
        salt="licensing.release.download",
        compress=True,
    )
    return release, signed


def resolve_download(signed_value, *, ip=None):
    try:
        payload = signing.loads(
            signed_value,
            salt="licensing.release.download",
            max_age=settings.LICENSE_UPDATE_URL_TTL_SECONDS,
        )
    except signing.BadSignature as error:
        raise LicenseTokenError("The update link is invalid or expired.") from error
    activation = (
        LicenseActivation.objects.select_related("purchase")
        .filter(
            id=payload.get("activation"),
            status=LicenseActivation.Status.ACTIVE,
            purchase__is_revoked=False,
        )
        .first()
    )
    release = LicenseRelease.objects.filter(
        id=payload.get("release"),
        is_active=True,
    ).first()
    if (
        not activation
        or not release
        or not release.download_url
        or not _release_for_purchase(release, activation.purchase)
        or release.product_id != activation.purchase.product_id
    ):
        raise LicenseEntitlementError("The update is no longer available.")
    require_active_demo(activation.purchase)
    if release.requires_active_support and (
        not activation.purchase.supported_until
        or activation.purchase.supported_until < release.published_at
    ):
        raise LicenseEntitlementError("Active support is required for this update.")
    _audit(LicenseAuditEvent.Action.DOWNLOAD, activation, ip)
    return release
