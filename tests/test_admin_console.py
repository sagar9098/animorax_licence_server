import json
import os
from datetime import timedelta
from pathlib import Path

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.licensing.models import LicenceExpiryReminder, SellingPlatform

from .test_selling_platforms import IssuedLicenceTests


class AdminConsoleTests(TestCase):
    def setUp(self):
        IssuedLicenceTests.setUp(self)
        self.owner = get_user_model().objects.create_superuser(
            username="console-owner@example.invalid",
            email="console-owner@example.invalid",
            password="Synthetic-test-password-only",
        )
        self.client.force_login(self.owner)

    def test_secure_issue_form_preserves_csrf_referer_and_rejects_foreign_origin(self):
        import re

        client = Client(enforce_csrf_checks=True)
        client.force_login(self.owner)
        url = reverse("admin:licensing_issue_purchase")
        response = client.get(url, secure=True)
        self.assertEqual(response["Referrer-Policy"], "same-origin")
        token = re.search(
            r'name="csrfmiddlewaretoken" value="([^"]+)"', response.content.decode()
        ).group(1)
        # Invalid form data avoids issuing an actual licence; passing CSRF reaches validation.
        data = {"csrfmiddlewaretoken": token, "customer_email": "invalid"}
        self.assertEqual(
            client.post(
                url, data, secure=True, HTTP_REFERER="https://testserver" + url
            ).status_code,
            200,
        )
        self.assertEqual(
            client.post(
                url, data, secure=True, HTTP_ORIGIN="https://foreign.example"
            ).status_code,
            403,
        )
        self.assertEqual(
            client.post(
                url, {}, secure=True, HTTP_REFERER="https://testserver" + url
            ).status_code,
            403,
        )

    def test_dashboard_is_branded_and_complete(self):
        response = self.client.get(reverse("admin:index"))
        self.assertContains(response, "Your licence workspace")
        self.assertContains(response, "admin-console.css")
        self.assertNotContains(response, "Django administration")
        for label in (
            "Purchases &amp; licences",
            "Selling platforms",
            "Expiry reminders",
            "Database backups",
            "Owner accounts",
        ):
            self.assertContains(response, label)

    def test_existing_management_pages_keep_the_console_shell(self):
        for name in (
            "licenseproduct",
            "licensepurchase",
            "licenseactivation",
            "licenserelease",
            "licenseauditevent",
            "sellingplatform",
            "licenceexpiryreminder",
        ):
            with self.subTest(name=name):
                response = self.client.get(
                    reverse(f"admin:licensing_{name}_changelist")
                )
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, "admin-console.css")
                self.assertNotContains(response, "Django administration")
        for name in ("user", "group"):
            self.assertContains(
                self.client.get(reverse(f"admin:auth_{name}_changelist")),
                "admin-console.css",
            )

    def test_platform_create_and_inline_validation_are_unchanged(self):
        url = reverse("admin:licensing_sellingplatform_add")
        data = {
            "code": "partner-store",
            "name": "Partner store",
            "is_active": "on",
            "_save": "Save",
        }
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 302)
        self.assertTrue(SellingPlatform.objects.filter(code="partner-store").exists())
        response = self.client.post(url, data)
        self.assertContains(response, "already exists")
        self.assertEqual(
            SellingPlatform.objects.filter(code="partner-store").count(), 1
        )

    def test_purchase_edit_keeps_keys_hidden_and_expiry_editable(self):
        response = self.client.get(
            reverse("admin:licensing_licensepurchase_change", args=[self.purchase.pk])
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="expires_at_0"')
        self.assertNotContains(response, 'name="encrypted_purchase_code"')
        self.assertNotContains(response, 'name="purchase_code_hash"')
        self.assertNotContains(response, self.code)
        self.assertContains(response, 'name="_continue"')
        self.assertContains(response, "More options")

    def test_anonymous_and_staff_permissions_are_not_expanded(self):
        self.client.logout()
        self.assertRedirects(
            self.client.get(reverse("admin:index")),
            "/admin/login/?next=/admin/",
            fetch_redirect_response=False,
        )
        user = get_user_model().objects.create_user(
            username="staff-fixture", password="Synthetic-password-only", is_staff=True
        )
        user.user_permissions.add(
            Permission.objects.get(codename="view_licenceexpiryreminder")
        )
        self.client.force_login(user)
        response = self.client.get(reverse("admin:index"))
        self.assertNotContains(response, "Delivery needs review")
        self.assertNotContains(response, "Issue a licence")
        self.assertEqual(
            self.client.get(
                reverse("admin:licensing_licenceexpiryreminder_changelist")
            ).status_code,
            403,
        )

    def test_csrf_and_custom_login_are_preserved(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.owner)
        self.assertEqual(
            client.post(
                reverse("admin:licensing_sellingplatform_add"),
                {"code": "blocked", "name": "Blocked"},
            ).status_code,
            403,
        )
        self.client.logout()
        response = self.client.get(reverse("admin:login"))
        self.assertContains(response, "Sign in to your workspace")
        self.assertContains(response, 'name="csrfmiddlewaretoken"')
        self.assertNotContains(response, "Django administration")

    def test_render_synthetic_browser_fixtures_when_requested(self):
        if os.environ.get("LICENCE_CONSOLE_CAPTURE_FIXTURES") != "1":
            return
        target = Path(__file__).resolve().parents[2] / "tmp/licence-console-ui"
        target.mkdir(parents=True, exist_ok=True)
        self.purchase.expires_at = timezone.now() + timedelta(days=20)
        self.purchase.save()
        LicenceExpiryReminder.objects.create(
            purchase=self.purchase,
            expiry_on=self.purchase.expires_at.date(),
            scheduled_for=timezone.now().date(),
            expires_at=self.purchase.expires_at,
            status="sent",
            attempts=1,
            sent_at=timezone.now(),
        )
        routes = {
            "dashboard": reverse("admin:index"),
            "purchases": reverse("admin:licensing_licensepurchase_changelist"),
            "purchase-edit": reverse(
                "admin:licensing_licensepurchase_change", args=[self.purchase.pk]
            ),
            "platforms": reverse("admin:licensing_sellingplatform_changelist"),
            "platform-add": reverse("admin:licensing_sellingplatform_add"),
            "platform-edit": reverse(
                "admin:licensing_sellingplatform_change", args=[self.platform.pk]
            ),
            "platform-delete": reverse(
                "admin:licensing_sellingplatform_delete", args=[self.platform.pk]
            ),
            "platform-history": reverse(
                "admin:licensing_sellingplatform_history", args=[self.platform.pk]
            ),
            "product-add": reverse("admin:licensing_licenseproduct_add"),
            "product-edit": reverse(
                "admin:licensing_licenseproduct_change", args=[self.product.pk]
            ),
            "release-add": reverse("admin:licensing_licenserelease_add"),
            "activation-add": reverse("admin:licensing_licenseactivation_add"),
            "group-add": reverse("admin:auth_group_add"),
            "user-add": reverse("admin:auth_user_add"),
            "password-change": reverse("admin:password_change"),
            "platform-popup": reverse("admin:licensing_sellingplatform_add")
            + "?_popup=1",
            "reminders": reverse("admin:licensing_licenceexpiryreminder_changelist"),
            "users": reverse("admin:auth_user_changelist"),
            "user-edit": reverse("admin:auth_user_change", args=[self.owner.pk]),
            "groups": reverse("admin:auth_group_changelist"),
            "products": "/licensing/?tab=products",
            "releases": "/licensing/?tab=releases",
            "activations": "/licensing/?tab=activations",
            "issue": reverse("admin:licensing_issue_purchase"),
            "database": reverse("licensing-portal:database-backup"),
            "mail": reverse("licensing-portal:mail-status", args=[self.purchase.pk]),
        }
        for name, route in routes.items():
            response = self.client.get(route)
            self.assertEqual(response.status_code, 200, route)
            (target / f"{name}.html").write_bytes(response.content)
        (target / "jsi18n.js").write_bytes(
            self.client.get(reverse("admin:jsi18n")).content
        )
        self.client.logout()
        (target / "login.html").write_bytes(
            self.client.get(reverse("admin:login")).content
        )
        (target / "routes.json").write_text(json.dumps(routes), encoding="utf-8")
