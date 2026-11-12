from datetime import date
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from unittest.mock import patch

from app import models
from app.tax import validate_transfer_tax


class TransferTaxValidationTests(TestCase):
    def setUp(self):
        self.seller = models.User.objects.create_user(
            username="tax_gate_seller",
            password="test-password",
            cnic="1111111111111",
            wallet="0x" + "1" * 40,
        )
        self.buyer = models.User.objects.create_user(
            username="tax_gate_buyer",
            password="test-password",
            cnic="2222222222222",
            wallet="0x" + "2" * 40,
        )
        self.land = models.Land.objects.create(
            user=self.seller,
            area=272,
            address="Test address",
            price=100000,
            survey_no="TEST-TAX-GATE-001",
            document="test-tax-gate.pdf",
        )
        self.land_request = models.Request.objects.create(
            sender=self.buyer,
            land=self.land,
            amount=100000,
            payment=True,
            offer_accept=True,
        )
        self.config = models.TaxRateConfig.objects.create(
            name="Transfer gate test config",
            effective_from=date.today(),
            is_active=True,
        )

    def create_assessment(self, paid=False):
        return models.TaxAssessment.objects.create(
            request=self.land_request,
            land=self.land,
            declared_value=Decimal("100000.00"),
            fbr_value=Decimal("90000.00"),
            assessed_value=Decimal("100000.00"),
            stamp_duty=Decimal("1000.00"),
            cvt=Decimal("2000.00"),
            seller_advance_tax=Decimal("3000.00"),
            buyer_advance_tax=Decimal("2000.00"),
            registration_fee=Decimal("1000.00"),
            total_seller_tax=Decimal("5000.00"),
            total_buyer_tax=Decimal("4000.00"),
            undervalued=False,
            psid="PSID-TEST-000001",
            paid=paid,
        )

    def create_clearance(self, status="clear"):
        return models.FbrClearance.objects.create(
            land=self.land,
            status=status,
            dues_amount=Decimal("0.00") if status == "clear" else Decimal("500.00"),
            reviewed_by=self.seller,
        )

    def test_missing_active_tax_configuration_blocks_transfer(self):
        self.config.delete()
        result = validate_transfer_tax(self.land_request)
        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], 503)

    def test_missing_assessment_blocks_without_creating_one(self):
        result = validate_transfer_tax(self.land_request)
        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], 409)
        self.assertFalse(
            models.TaxAssessment.objects.filter(request=self.land_request).exists()
        )

    def test_unpaid_assessment_blocks_and_returns_psid(self):
        assessment = self.create_assessment(paid=False)
        result = validate_transfer_tax(self.land_request)
        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], 402)
        self.assertEqual(result["psid"], assessment.psid)

    def test_missing_fbr_clearance_blocks_transfer(self):
        self.create_assessment(paid=True)
        result = validate_transfer_tax(self.land_request)
        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], 403)

    def test_flagged_fbr_clearance_blocks_transfer(self):
        self.create_assessment(paid=True)
        self.create_clearance(status="flagged")
        result = validate_transfer_tax(self.land_request)
        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], 403)

    def test_paid_assessment_and_clearance_allow_transfer(self):
        assessment = self.create_assessment(paid=True)
        self.create_clearance(status="clear")
        result = validate_transfer_tax(self.land_request)
        self.assertEqual(result, {"ok": True})
        assessment.refresh_from_db()
        self.assertTrue(assessment.paid)
        self.assertEqual(assessment.psid, "PSID-TEST-000001")


    def post_transfer_endpoint(self):
        self.client.force_login(
            self.seller,
            backend='django.contrib.auth.backends.ModelBackend',
        )
        response = self.client.post(
            reverse("prepare-land-transfer"),
            {"request_id": self.land_request.pk},
        )
        return response

    @patch("app.nadra_mock.identity_missing", return_value=None)
    def test_endpoint_blocks_unpaid_assessment(self, mocked_identity):
        self.create_assessment(paid=False)

        response = self.post_transfer_endpoint()

        self.assertEqual(response.status_code, 402)
        self.assertFalse(response.json()["success"])
        self.assertIn("PSID", response.json()["error"])

    @patch("app.nadra_mock.identity_missing", return_value=None)
    def test_endpoint_blocks_missing_clearance(self, mocked_identity):
        self.create_assessment(paid=True)

        response = self.post_transfer_endpoint()

        self.assertEqual(response.status_code, 403)
        self.assertFalse(response.json()["success"])
        self.assertIn("clearance", response.json()["error"].lower())

    @patch("app.nadra_mock.identity_missing", return_value=None)
    def test_endpoint_blocks_flagged_clearance(self, mocked_identity):
        self.create_assessment(paid=True)
        self.create_clearance(status="flagged")

        response = self.post_transfer_endpoint()

        self.assertEqual(response.status_code, 403)
        self.assertFalse(response.json()["success"])

    @patch("app.nadra_mock.identity_missing", return_value=None)
    def test_endpoint_allows_paid_and_cleared_transfer_preparation(
        self, mocked_identity
    ):
        self.create_assessment(paid=True)
        self.create_clearance(status="clear")

        self.land.contract_id = "0x" + "a" * 40
        self.land.save(update_fields=["contract_id", "updated_at"])

        response = self.post_transfer_endpoint()

        self.assertEqual(response.status_code, 200, response.content.decode())
        self.assertTrue(response.json()["success"])
        self.assertEqual(response.json()["request_id"], self.land_request.pk)
