from datetime import date
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.contrib.auth.models import Group
from django.utils import timezone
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
        self.fbr_group = Group.objects.create(name="FBR Officer")
        self.fbr_officer = models.User.objects.create_user(
            username="tax_gate_fbr_officer",
            password="test-password",
            cnic="3333333333333",
            wallet="0x" + "3" * 40,
        )
        self.fbr_officer.groups.add(self.fbr_group)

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
        self.official_area = models.AdministrativeArea.objects.create(
            name="Transfer Gate District",
            area_type="district",
            is_active=True,
            code="TGD1",
        )

    def create_official_record(self, status="active", verified=True):
        return models.OfficialLandRecord.objects.create(
            land=self.land,
            administrative_area=self.official_area,
            official_record_no="OLR-TRANSFER-GATE-001",
            status=status,
            government_verified=verified,
            source_reference="Transfer Gate Revenue Register",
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
            reviewed_by=self.fbr_officer,
            reviewed_at=timezone.now(),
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


    def test_clearance_without_reviewer_blocks_transfer(self):
        self.create_assessment(paid=True)
        models.FbrClearance.objects.create(
            land=self.land,
            status="clear",
            dues_amount=Decimal("0.00"),
            reviewed_at=timezone.now(),
        )
        result = validate_transfer_tax(self.land_request)
        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], 403)

    def test_clearance_without_review_timestamp_blocks_transfer(self):
        self.create_assessment(paid=True)
        models.FbrClearance.objects.create(
            land=self.land,
            status="clear",
            dues_amount=Decimal("0.00"),
            reviewed_by=self.fbr_officer,
        )
        result = validate_transfer_tax(self.land_request)
        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], 403)

    def test_clearance_from_unauthorized_reviewer_blocks_transfer(self):
        self.create_assessment(paid=True)
        clearance = self.create_clearance(status="clear")
        clearance.reviewed_by = self.seller
        clearance.save(update_fields=["reviewed_by", "updated_at"])

        result = validate_transfer_tax(self.land_request)
        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], 403)

    def test_clearance_from_inactive_reviewer_blocks_transfer(self):
        self.create_assessment(paid=True)
        clearance = self.create_clearance(status="clear")
        self.fbr_officer.is_active = False
        self.fbr_officer.save(update_fields=["is_active"])

        result = validate_transfer_tax(self.land_request)
        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], 403)

    def test_clearance_with_nonzero_dues_blocks_transfer(self):
        self.create_assessment(paid=True)
        clearance = self.create_clearance(status="clear")
        clearance.dues_amount = Decimal("100.00")
        clearance.save(update_fields=["dues_amount", "updated_at"])

        result = validate_transfer_tax(self.land_request)
        self.assertFalse(result["ok"])
        self.assertEqual(result["status"], 403)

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
    def test_endpoint_blocks_blocked_official_record(self, mocked_identity):
        self.create_assessment(paid=True)
        self.create_clearance(status="clear")
        self.create_official_record(status="blocked", verified=True)
        self.land.contract_id = "0x" + "a" * 40
        self.land.save(update_fields=["contract_id", "updated_at"])

        response = self.post_transfer_endpoint()

        self.assertEqual(response.status_code, 403)
        self.assertFalse(response.json()["success"])
        self.assertIn("official land record", response.json()["error"].lower())

    @patch("app.nadra_mock.identity_missing", return_value=None)
    def test_endpoint_blocks_disputed_official_record(self, mocked_identity):
        self.create_assessment(paid=True)
        self.create_clearance(status="clear")
        self.create_official_record(status="disputed", verified=True)
        self.land.contract_id = "0x" + "a" * 40
        self.land.save(update_fields=["contract_id", "updated_at"])

        response = self.post_transfer_endpoint()

        self.assertEqual(response.status_code, 403)
        self.assertFalse(response.json()["success"])

    @patch("app.nadra_mock.identity_missing", return_value=None)
    def test_endpoint_blocks_unverified_active_official_record(self, mocked_identity):
        self.create_assessment(paid=True)
        self.create_clearance(status="clear")
        self.create_official_record(status="active", verified=False)
        self.land.contract_id = "0x" + "a" * 40
        self.land.save(update_fields=["contract_id", "updated_at"])

        response = self.post_transfer_endpoint()

        self.assertEqual(response.status_code, 403)
        self.assertFalse(response.json()["success"])
        self.assertIn("government-verified", response.json()["error"].lower())

    @patch("app.nadra_mock.identity_missing", return_value=None)
    def test_endpoint_allows_active_verified_official_record(self, mocked_identity):
        self.create_assessment(paid=True)
        self.create_clearance(status="clear")
        self.create_official_record(status="active", verified=True)
        self.land.contract_id = "0x" + "a" * 40
        self.land.save(update_fields=["contract_id", "updated_at"])

        response = self.post_transfer_endpoint()

        self.assertEqual(response.status_code, 200, response.content.decode())
        self.assertTrue(response.json()["success"])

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


class FbrClearanceViewTests(TestCase):
    def setUp(self):
        self.group = Group.objects.create(name="FBR Officer")
        self.officer = models.User.objects.create_user(
            username="fbr_view_officer",
            password="test-password",
            cnic="4444444444444",
            wallet="0x" + "4" * 40,
        )
        self.officer.groups.add(self.group)

        self.citizen = models.User.objects.create_user(
            username="fbr_view_citizen",
            password="test-password",
            cnic="5555555555555",
            wallet="0x" + "5" * 40,
        )

        self.land = models.Land.objects.create(
            user=self.citizen,
            area=272,
            address="FBR view test property",
            price=100000,
            survey_no="FBR-VIEW-TEST-001",
            document="fbr-view-test.pdf",
            verfy=True,
            for_sell=True,
        )

        self.url = reverse("fbr-clearance")

    def login_as_officer(self):
        self.client.force_login(
            self.officer,
            backend="django.contrib.auth.backends.ModelBackend",
        )

    def test_unauthorized_user_cannot_access_fbr_clearance(self):
        self.client.force_login(
            self.citizen,
            backend="django.contrib.auth.backends.ModelBackend",
        )
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 403)

    def test_fbr_officer_can_record_clearance(self):
        self.login_as_officer()

        response = self.client.post(
            self.url,
            {
                "land_id": self.land.pk,
                "action": "clear",
                "dues": "",
                "remarks": "Officer reviewed test record",
            },
        )

        self.assertEqual(response.status_code, 302)
        clearance = models.FbrClearance.objects.get(land=self.land)
        self.assertEqual(clearance.status, "clear")
        self.assertEqual(clearance.dues_amount, Decimal("0.00"))
        self.assertEqual(clearance.reviewed_by, self.officer)
        self.assertIsNotNone(clearance.reviewed_at)

    def test_fbr_officer_can_flag_positive_dues(self):
        self.login_as_officer()

        response = self.client.post(
            self.url,
            {
                "land_id": self.land.pk,
                "action": "flag",
                "dues": "1250.50",
                "remarks": "Pending dues",
            },
        )

        self.assertEqual(response.status_code, 302)
        clearance = models.FbrClearance.objects.get(land=self.land)
        self.assertEqual(clearance.status, "flagged")
        self.assertEqual(clearance.dues_amount, Decimal("1250.50"))
        self.assertEqual(clearance.reviewed_by, self.officer)
        self.assertIsNotNone(clearance.reviewed_at)

        self.land.refresh_from_db()
        self.assertFalse(self.land.for_sell)

    def test_invalid_flagged_dues_are_rejected(self):
        self.login_as_officer()

        invalid_values = [
            "",
            "abc",
            "NaN",
            "Infinity",
            "-Infinity",
            "0",
            "-10",
            "1.234",
            "100000000000000",
        ]

        for value in invalid_values:
            with self.subTest(dues=value):
                response = self.client.post(
                    self.url,
                    {
                        "land_id": self.land.pk,
                        "action": "flag",
                        "dues": value,
                        "remarks": "Invalid amount test",
                    },
                )
                self.assertEqual(response.status_code, 302)

        self.assertFalse(
            models.FbrClearance.objects.filter(land=self.land).exists()
        )

    def test_invalid_land_id_does_not_create_clearance(self):
        self.login_as_officer()

        response = self.client.post(
            self.url,
            {
                "land_id": "999999999",
                "action": "clear",
                "dues": "",
            },
        )

        self.assertEqual(response.status_code, 302)
        self.assertFalse(
            models.FbrClearance.objects.filter(land=self.land).exists()
        )
