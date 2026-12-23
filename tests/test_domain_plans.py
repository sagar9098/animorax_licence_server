import uuid

from django.test import TestCase, TransactionTestCase

from apps.licensing.exceptions import LicenseError
from apps.licensing.models import LicenseActivation, LicensePurchase
from apps.licensing.services import activate_license, transfer_license, validate_license
from tests.test_selling_platforms import IssuedLicenceTests


class DomainPlanTests(TestCase):
    setUp = IssuedLicenceTests.setUp

    def activate(self, **changes):
        return activate_license(**{**self.data, **changes})

    def test_all_plans_replace_oldest_and_reject_old_token(self):
        for limit in (1, 3, 10):
            with self.subTest(limit=limit):
                self.purchase.activations.all().delete()
                self.purchase.domain_limit = limit
                self.purchase.save()
                entries = [
                    self.activate(
                        domain=f"shop-{i}.example.com", installation_id=uuid.uuid4()
                    )
                    for i in range(limit + 1)
                ]
                self.assertEqual(
                    self.purchase.activations.filter(
                        status="active", environment="production"
                    ).count(),
                    limit,
                )
                first, token, _ = entries[0]
                first.refresh_from_db()
                self.assertEqual(first.status, "deactivated")
                with self.assertRaises(LicenseError):
                    validate_license(
                        token=token,
                        domain=first.domain,
                        installation_id=first.installation_id,
                        app_version="1",
                    )
                newest, token, _ = entries[-1]
                validate_license(
                    token=token,
                    domain=newest.domain,
                    installation_id=newest.installation_id,
                    app_version="1",
                )

    def test_same_domain_reinstall_replaces_old_even_below_capacity(self):
        self.purchase.domain_limit = 3
        self.purchase.save()
        first, _, _ = self.activate()
        self.activate(installation_id=uuid.uuid4())
        first.refresh_from_db()
        self.assertEqual(first.status, "deactivated")
        self.assertEqual(self.purchase.activations.filter(status="active").count(), 1)

    def test_same_installation_moved_to_another_domain(self):
        first, _, _ = self.activate()
        self.activate(domain="new.example.com")
        first.refresh_from_db()
        self.assertEqual(first.status, "deactivated")

    def test_retry_does_not_consume_another_slot(self):
        first, _, _ = self.activate()
        again, _, created = self.activate()
        self.assertEqual(first.pk, again.pk)
        self.assertFalse(created)
        self.assertEqual(self.purchase.activations.count(), 1)

    def test_buyer_cannot_select_a_larger_plan_in_activation_request(self):
        payload = {
            **self.data,
            "installation_id": str(uuid.uuid4()),
            "domain_limit": 10,
        }
        response = self.client.post(
            "/api/v1/licences/activate/", payload, content_type="application/json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(self.purchase.activations.exists())

    def test_issue_form_saves_selected_plan(self):
        from apps.licensing.admin import IssueLicenceForm

        form = IssueLicenceForm(
            data={
                "product": str(self.product.pk),
                "platform": self.platform.pk,
                "customer_email": "plan@example.com",
                "order_reference": "plan-3",
                "domain_limit": "3",
            }
        )
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["domain_limit"], 3)
        from types import SimpleNamespace

        from apps.licensing.services import issue_purchase

        purchase, _ = issue_purchase(
            **form.cleaned_data, actor=SimpleNamespace(is_superuser=True, pk=1)
        )
        purchase.refresh_from_db()
        self.assertEqual(purchase.effective_domain_limit, 3)

    def test_token_cannot_validate_for_another_domain_or_device(self):
        first, token, _ = self.activate()
        for change in (
            {"domain": "other.example.com"},
            {"installation_id": uuid.uuid4()},
        ):
            with self.subTest(change=change), self.assertRaises(LicenseError):
                validate_license(
                    **{
                        "token": token,
                        "domain": first.domain,
                        "installation_id": first.installation_id,
                        "app_version": "1",
                        **change,
                    }
                )

    def test_codecanyon_always_one_even_if_product_or_purchase_has_ten(self):
        self.purchase.domain_limit = 10
        self.purchase.verification_source = LicensePurchase.VerificationSource.ENVATO
        self.assertEqual(self.purchase.effective_domain_limit, 1)
        self.product.maximum_production_activations = 10
        self.product.envato_item_id = 123
        self.product.save()
        from unittest.mock import Mock

        from django.utils import timezone

        from apps.licensing.providers import VerifiedSale

        verifier = Mock()
        verifier.verify.return_value = VerifiedSale(
            item_id=123,
            buyer_username="buyer",
            license_type="Regular",
            purchased_at=timezone.now(),
            supported_until=None,
        )
        code = str(uuid.uuid4())
        first, _, _ = self.activate(
            purchase_code=code, platform_code="envato", verifier=verifier
        )
        self.activate(
            purchase_code=code,
            platform_code="envato",
            verifier=verifier,
            domain="next.example.com",
            installation_id=uuid.uuid4(),
        )
        first.refresh_from_db()
        self.assertEqual(first.status, "deactivated")
        self.assertEqual(first.purchase.effective_domain_limit, 1)

    def test_staging_is_deactivated_with_replaced_production(self):
        self.activate()
        staging, _, _ = self.activate(
            domain="stage.example.com",
            environment="staging",
            installation_id=uuid.uuid4(),
        )
        self.activate(domain="new.example.com", installation_id=uuid.uuid4())
        staging.refresh_from_db()
        self.assertEqual(staging.status, "deactivated")

    def test_transfer_to_existing_domain_does_not_duplicate_domain(self):
        self.purchase.domain_limit = 3
        self.purchase.save()
        first, token, _ = self.activate()
        second, _, _ = self.activate(
            domain="second.example.com", installation_id=uuid.uuid4()
        )
        transfer_license(
            token=token,
            domain=first.domain,
            installation_id=first.installation_id,
            new_domain=second.domain,
            new_installation_id=uuid.uuid4(),
            app_version="1",
        )
        self.assertEqual(
            LicenseActivation.objects.filter(
                purchase=self.purchase, status="active"
            ).count(),
            1,
        )

    def test_disabled_product_cannot_renew_existing_activation(self):
        activation, token, _ = self.activate()
        self.product.is_active = False
        self.product.save()
        with self.assertRaises(LicenseError):
            validate_license(
                token=token,
                domain=activation.domain,
                installation_id=activation.installation_id,
                app_version="1",
            )

    def test_deactivating_production_also_deactivates_staging(self):
        from apps.licensing.services import deactivate_license

        production, token, _ = self.activate()
        staging, _, _ = self.activate(
            domain="stage.example.com",
            environment="staging",
            installation_id=uuid.uuid4(),
        )
        deactivate_license(
            token=token,
            domain=production.domain,
            installation_id=production.installation_id,
        )
        staging.refresh_from_db()
        self.assertEqual(staging.status, "deactivated")

    def test_orphaned_staging_cannot_renew_after_author_revocation(self):
        production, _, _ = self.activate()
        staging, token, _ = self.activate(
            domain="stage.example.com",
            environment="staging",
            installation_id=uuid.uuid4(),
        )
        production.status = "revoked"
        production.save()
        with self.assertRaises(LicenseError):
            validate_license(
                token=token,
                domain=staging.domain,
                installation_id=staging.installation_id,
                app_version="1",
            )

    def test_transfer_to_active_staging_returns_safe_error_and_keeps_production(self):
        production, token, _ = self.activate()
        staging, _, _ = self.activate(
            domain="stage.example.com",
            environment="staging",
            installation_id=uuid.uuid4(),
        )
        with self.assertRaises(LicenseError):
            transfer_license(
                token=token,
                domain=production.domain,
                installation_id=production.installation_id,
                new_domain="next.example.com",
                new_installation_id=staging.installation_id,
                app_version="1",
            )
        production.refresh_from_db()
        self.assertEqual(production.status, "active")

    def test_release_without_download_keeps_version_notice(self):
        from django.utils import timezone

        from apps.licensing.models import LicenseRelease
        from apps.licensing.services import check_release

        activation, token, _ = self.activate()
        LicenseRelease.objects.create(
            product=self.product,
            version="2.0.0",
            target_platforms=["direct"],
            published_at=timezone.now(),
            requires_active_support=False,
        )
        release, signed = check_release(
            token=token,
            domain=activation.domain,
            installation_id=activation.installation_id,
            current_version="1.0.0",
        )
        self.assertEqual(release.version, "2.0.0")
        self.assertIsNone(signed)
        response = self.client.post(
            "/api/v1/licences/releases/check/",
            {
                "token": token,
                "domain": activation.domain,
                "installation_id": str(activation.installation_id),
                "current_version": "1.0.0",
            },
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.json()["data"]["download_url"])
        self.assertTrue(response.json()["data"]["update_available"])

    def test_release_form_accepts_empty_url_and_hash_but_rejects_invalid_values(self):
        from django.utils import timezone

        from apps.licensing.portal_forms import ReleaseForm

        data = {
            "product": str(self.product.pk),
            "version": "2.0.0",
            "published_at": timezone.now().strftime("%Y-%m-%dT%H:%M"),
            "is_active": True,
        }
        form = ReleaseForm(data=data)
        self.assertTrue(form.is_valid(), form.errors)
        self.assertIn('type="checkbox"', str(form["target_platforms"]))
        targeted = ReleaseForm(data={**data, "target_platforms": ["direct"]})
        self.assertTrue(targeted.is_valid(), targeted.errors)
        saved = targeted.save()
        saved.refresh_from_db()
        self.assertEqual(saved.target_platforms, ["direct"])
        self.assertFalse(ReleaseForm(data={**data, "sha256": "bad"}).is_valid())
        self.assertFalse(
            ReleaseForm(
                data={**data, "download_url": "http://example.com/file.zip"}
            ).is_valid()
        )

    def test_release_audience_follows_purchase_platform(self):
        from django.utils import timezone

        from apps.licensing.models import LicenseRelease
        from apps.licensing.services import check_release

        activation, token, _ = self.activate()
        release = LicenseRelease.objects.create(
            product=self.product,
            version="9.0.0",
            published_at=timezone.now(),
            requires_active_support=False,
            target_platforms=["envato"],
        )
        data = {
            "token": token,
            "domain": activation.domain,
            "installation_id": activation.installation_id,
            "current_version": "1.0.0",
        }
        self.assertEqual(check_release(**data), (None, None))
        release.target_platforms = ["direct"]
        release.save()
        self.assertEqual(check_release(**data)[0].pk, release.pk)
        release.target_platforms = []
        release.save()
        self.assertEqual(check_release(**data), (None, None))

    def test_removed_platform_cannot_use_previously_issued_download_link(self):
        from django.utils import timezone

        from apps.licensing.models import LicenseRelease
        from apps.licensing.services import check_release, resolve_download

        activation, token, _ = self.activate()
        release = LicenseRelease.objects.create(
            product=self.product,
            version="9.0.0",
            published_at=timezone.now(),
            requires_active_support=False,
            target_platforms=["direct"],
            download_url="https://example.com/update.zip",
        )
        _, signed = check_release(
            token=token,
            domain=activation.domain,
            installation_id=activation.installation_id,
            current_version="1.0.0",
        )
        self.assertTrue(signed)
        release.target_platforms = ["envato"]
        release.save()
        with self.assertRaises(LicenseError):
            resolve_download(signed)


class ConcurrentDomainPlanTests(TransactionTestCase):
    setUp = IssuedLicenceTests.setUp

    def test_parallel_activations_cannot_exceed_plan(self):
        from concurrent.futures import ThreadPoolExecutor

        from django.db import connections

        for limit in (1, 3, 10):
            self.purchase.activations.all().delete()
            self.purchase.domain_limit = limit
            self.purchase.save()

            def activate(index):
                try:
                    return activate_license(
                        **{
                            **self.data,
                            "domain": f"parallel-{index}.example.com",
                            "installation_id": uuid.uuid4(),
                        }
                    )[0].pk
                finally:
                    connections.close_all()

            with ThreadPoolExecutor(max_workers=4) as pool:
                results = list(pool.map(activate, range(limit + 2)))
            self.assertEqual(len(results), limit + 2)
            self.assertEqual(
                self.purchase.activations.filter(
                    status="active", environment="production"
                ).count(),
                limit,
            )
