import uuid
from types import SimpleNamespace
from unittest.mock import Mock
from django.test import TestCase, override_settings
from django.core.exceptions import PermissionDenied
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives import serialization
from apps.licensing.models import LicenseProduct, SellingPlatform, LicensePurchase
from apps.licensing.services import issue_purchase, activate_license, refresh_support_window
from apps.licensing.exceptions import LicenseError
from apps.licensing.providers import VerifiedSale
from django.utils import timezone

class IssuedLicenceTests(TestCase):
    def setUp(self):
        key=Ed25519PrivateKey.generate()
        self.config=override_settings(LICENSE_PURCHASE_ENCRYPTION_KEY=Fernet.generate_key().decode(),LICENSE_ED25519_PRIVATE_KEY=key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()).decode(),LICENSE_ED25519_PUBLIC_KEY=key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo).decode(),LICENSE_SERVER_ROLE='author')
        self.config.enable();self.addCleanup(self.config.disable)
        self.product=LicenseProduct.objects.create(code='test',name='Test',current_version='1')
        self.platform=SellingPlatform.objects.create(code='direct',name='Direct store')
        self.purchase,self.code=issue_purchase(product=self.product,platform=self.platform,customer_email='buyer@example.com',order_reference='sale-1',actor=SimpleNamespace(is_superuser=True,pk=1))
        self.data=dict(product_code='test',purchase_code=self.code,customer_email='buyer@example.com',domain='example.com',installation_id=uuid.uuid4(),app_version='1',environment='production',platform_code='direct')
    def test_issued_code_activates_and_respects_domain_limit(self):
        activation,token,created=activate_license(**self.data)
        self.assertEqual(activation.purchase_id,self.purchase.pk);self.assertTrue(token)
        with self.assertRaises(LicenseError):activate_license(**{**self.data,'installation_id':uuid.uuid4(),'domain':'another.example'})
    def test_mismatched_details_rejected(self):
        for patch in [{'platform_code':'envato'},{'customer_email':'other@example.com'},{'purchase_code':str(uuid.uuid4())}]:
            with self.subTest(patch=patch),self.assertRaises(LicenseError):activate_license(**{**self.data,**patch})
    def test_revoked_code_rejected(self):
        self.purchase.is_revoked=True;self.purchase.save()
        with self.assertRaises(LicenseError):activate_license(**self.data)
    def test_disabled_platform_rejected(self):
        self.platform.is_active=False;self.platform.save()
        with self.assertRaises(LicenseError):activate_license(**self.data)
    def test_issued_support_never_calls_envato(self):
        verifier=Mock();refresh_support_window(self.purchase,verifier=verifier);verifier.verify.assert_not_called()
    def test_non_author_cannot_issue(self):
        with self.assertRaises(LicenseError):issue_purchase(product=self.product,platform=self.platform,customer_email='x@example.com',order_reference='x',actor=SimpleNamespace(is_superuser=False))
    def test_platforms_api(self):
        response=self.client.post('/api/v1/licences/platforms/',{},content_type='application/json')
        self.assertEqual(response.status_code,200)
        self.assertIn({'code':'direct','name':'Direct store'},response.json()['data']['platforms'])
    def test_existing_envato_activation_keeps_default_platform(self):
        self.product.envato_item_id=123;self.product.save()
        verifier=Mock();verifier.verify.return_value=VerifiedSale(item_id=123,buyer_username='legacy',license_type='Regular',purchased_at=timezone.now(),supported_until=None)
        data={**self.data,'purchase_code':str(uuid.uuid4()),'verifier':verifier};data.pop('platform_code')
        activation,_,_=activate_license(**data)
        self.assertEqual(activation.purchase.verification_source,'envato');verifier.verify.assert_called_once()
    def test_issue_page_is_private(self):
        self.assertEqual(self.client.get('/admin/licensing/licensepurchase/issue/').status_code,302)
