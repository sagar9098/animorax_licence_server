from apps.common import api_serializers as serializers

from .models import (
    LicenseActivation,
    LicenseAuditEvent,
    LicenseProduct,
    LicenseRelease,
    SellingPlatform,
)
from .purchase_codes import valid_purchase_code

PURCHASE_CODE_PATTERN = (
    r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
)


class ActivateLicenseSerializer(serializers.Serializer):
    platform_code = serializers.SlugField(max_length=64, default="envato")
    product_code = serializers.SlugField(max_length=64)
    # Reject malformed codes locally instead of spending Envato API quota.
    purchase_code = serializers.CharField(
        max_length=36,
        trim_whitespace=True,
        write_only=True,
    )
    customer_email = serializers.EmailField()
    domain = serializers.CharField(max_length=253)
    installation_id = serializers.UUIDField()
    app_version = serializers.CharField(max_length=32)
    environment = serializers.ChoiceField(choices=LicenseActivation.Environment.choices)

    def validate(self, attrs):
        if not valid_purchase_code(attrs["purchase_code"], attrs["platform_code"]):
            raise serializers.ValidationError({"purchase_code": "Enter a valid licence code for the selected purchase platform."})
        return attrs


class TokenBoundSerializer(serializers.Serializer):
    token = serializers.CharField(write_only=True)
    domain = serializers.CharField(max_length=253)
    installation_id = serializers.UUIDField()


class ValidateLicenseSerializer(TokenBoundSerializer):
    app_version = serializers.CharField(max_length=32)


class TransferLicenseSerializer(TokenBoundSerializer):
    new_domain = serializers.CharField(max_length=253)
    new_installation_id = serializers.UUIDField()
    app_version = serializers.CharField(max_length=32)


class ReleaseCheckSerializer(TokenBoundSerializer):
    current_version = serializers.CharField(max_length=32)


class LicenseProductSerializer(serializers.ModelSerializer):
    envato_item_id = serializers.IntegerField(
        required=False, allow_null=True, min_value=1
    )

    def validate_gumroad_product_id(self, value):
        return (value or "").strip() or None

    def validate_maximum_production_activations(self, value):
        if value not in (1, 3, 10):
            raise serializers.ValidationError("Choose a 1, 3 or 10 domain plan.")
        return value
    class Meta:
        model = LicenseProduct
        fields = (
            "id",
            "code",
            "name",
            "envato_item_id",
            "gumroad_product_id",
            "licence_validity_days",
            "current_version",
            "maximum_production_activations",
            "is_active",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")


class LicenseReleaseSerializer(serializers.ModelSerializer):
    class Meta:
        model = LicenseRelease
        fields = (
            "id",
            "product",
            "version",
            "download_url",
            "sha256",
            "release_notes",
            "target_platforms",
            "requires_active_support",
            "published_at",
            "is_active",
        )
        read_only_fields = ("id",)

    def validate_target_platforms(self, value):
        allowed = {"envato", *SellingPlatform.objects.values_list("code", flat=True)}
        if not isinstance(value, list) or any(not isinstance(code, str) or code not in allowed for code in value):
            raise serializers.ValidationError("Select valid purchase platforms.")
        return list(dict.fromkeys(value))

    def validate_download_url(self, value):
        if value and not value.startswith("https://"):
            raise serializers.ValidationError("Release downloads must use HTTPS.")
        return value

    def validate_sha256(self, value):
        clean = value.casefold()
        if clean and (len(clean) != 64 or any(char not in "0123456789abcdef" for char in clean)):
            raise serializers.ValidationError(
                "Provide a lowercase 64-character SHA-256 digest."
            )
        return clean


class LicenseActivationAdminSerializer(serializers.ModelSerializer):
    expires_at = serializers.DateTimeField(source="purchase.effective_expiry", read_only=True)
    product_code = serializers.CharField(source="purchase.product.code", read_only=True)
    buyer_username = serializers.CharField(
        source="purchase.buyer_username", read_only=True
    )
    verification_source = serializers.CharField(
        source="purchase.verification_source", read_only=True
    )

    class Meta:
        model = LicenseActivation
        fields = (
            "id",
            "product_code",
            "buyer_username",
            "verification_source",
            "installation_id",
            "domain",
            "environment",
            "status",
            "app_version",
            "activated_at",
            "last_validated_at",
            "grace_expires_at",
            "expires_at",
            "deactivated_at",
        )


class LicenseAuditSerializer(serializers.ModelSerializer):
    class Meta:
        model = LicenseAuditEvent
        fields = (
            "id",
            "activation",
            "action",
            "domain",
            "installation_id",
            "safe_code",
            "requested_ip",
            "metadata",
            "created_at",
        )
