from decimal import Decimal

from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse

from app import models


class FbrClearanceAuditTests(TestCase):

    def setUp(self):
        self.group = Group.objects.create(name="FBR Officer")

        self.officer = models.User.objects.create_user(
            username="fbr_audit_officer",
            password="test-password",
            cnic="4666666666666",
            wallet="0x" + "6" * 40,
        )
        self.officer.groups.add(self.group)

        self.owner = models.User.objects.create_user(
            username="fbr_audit_owner",
            password="test-password",
            cnic="4777777777777",
            wallet="0x" + "7" * 40,
        )

        self.buyer = models.User.objects.create_user(
            username="fbr_audit_buyer",
            password="test-password",
            cnic="4888888888888",
            wallet="0x" + "8" * 40,
        )

        self.land = models.Land.objects.create(
            user=self.owner,
            area=272,
            address="FBR Audit Test Property",
            price=100000,
            survey_no="FBR-AUDIT-TEST-001",
            document="fbr-audit-test.pdf",
            verfy=True,
            for_sell=True,
        )

        self.url = reverse("fbr-clearance")
        self.client.force_login(
            self.officer,
            backend="django.contrib.auth.backends.ModelBackend",
        )

    def post_clearance(self, action, dues="", remarks=""):
        return self.client.post(
            self.url,
            {
                "land_id": self.land.pk,
                "action": action,
                "dues": dues,
                "remarks": remarks,
            },
        )

    def test_new_clearance_creates_created_audit_snapshot(self):
        response = self.post_clearance(
            "clear",
            remarks="Initial FBR clearance",
        )

        self.assertEqual(response.status_code, 302)

        clearance = models.FbrClearance.objects.get(land=self.land)
        log = models.FbrClearanceAuditLog.objects.get(land=self.land)

        self.assertEqual(log.action, "created")
        self.assertEqual(log.performed_by, self.officer)
        self.assertEqual(log.previous_status, "")
        self.assertEqual(log.new_status, "clear")
        self.assertEqual(log.previous_dues_amount, Decimal("0.00"))
        self.assertEqual(log.new_dues_amount, Decimal("0.00"))
        self.assertEqual(log.new_remarks, "Initial FBR clearance")
        self.assertEqual(
            log.new_reviewed_by_username,
            self.officer.username,
        )
        self.assertIsNotNone(log.new_reviewed_at)
        self.assertEqual(clearance.status, "clear")

    def test_updating_clearance_preserves_previous_and_new_values(self):
        self.post_clearance(
            "clear",
            remarks="First review",
        )

        response = self.post_clearance(
            "flag",
            dues="1250.50",
            remarks="Pending tax dues",
        )

        self.assertEqual(response.status_code, 302)

        logs = models.FbrClearanceAuditLog.objects.filter(
            land=self.land
        ).order_by("pk")

        self.assertEqual(logs.count(), 2)

        created_log, updated_log = list(logs)

        self.assertEqual(created_log.action, "created")
        self.assertEqual(updated_log.action, "updated")

        self.assertEqual(updated_log.previous_status, "clear")
        self.assertEqual(updated_log.new_status, "flagged")
        self.assertEqual(
            updated_log.previous_remarks,
            "First review",
        )
        self.assertEqual(
            updated_log.new_remarks,
            "Pending tax dues",
        )
        self.assertEqual(
            updated_log.new_dues_amount,
            Decimal("1250.50"),
        )
        self.assertEqual(
            updated_log.previous_reviewed_by_username,
            self.officer.username,
        )
        self.assertEqual(
            updated_log.new_reviewed_by_username,
            self.officer.username,
        )
        self.assertIsNotNone(updated_log.previous_reviewed_at)
        self.assertIsNotNone(updated_log.new_reviewed_at)

        clearance = models.FbrClearance.objects.get(land=self.land)
        self.assertEqual(clearance.status, "flagged")
        self.assertEqual(clearance.dues_amount, Decimal("1250.50"))

        self.land.refresh_from_db()
        self.assertFalse(self.land.for_sell)

    def test_transfer_resets_clearance_and_preserves_audit_history(self):
        self.post_clearance(
            "clear",
            remarks="Clear before transfer",
        )

        clearance = models.FbrClearance.objects.get(land=self.land)
        original_review_time = clearance.reviewed_at

        models.LandTransferHistory.objects.create(
            land=self.land,
            previous_owner=self.owner,
            new_owner=self.buyer,
            transaction_hash="0x" + "a" * 64,
            contract_address="0x" + "b" * 40,
        )

        self.assertFalse(
            models.FbrClearance.objects.filter(land=self.land).exists()
        )

        logs = models.FbrClearanceAuditLog.objects.filter(
            land=self.land
        ).order_by("pk")

        self.assertEqual(logs.count(), 2)

        reset_log = logs.get(action="reset_after_transfer")

        self.assertEqual(reset_log.previous_status, "clear")
        self.assertEqual(reset_log.new_status, "")
        self.assertEqual(
            reset_log.previous_remarks,
            "Clear before transfer",
        )
        self.assertEqual(
            reset_log.previous_reviewed_by_username,
            self.officer.username,
        )
        self.assertEqual(
            reset_log.previous_reviewed_at,
            original_review_time,
        )
        self.assertEqual(reset_log.new_reviewed_by_username, "")
        self.assertIsNone(reset_log.new_reviewed_at)
        self.assertIsNone(reset_log.performed_by)

    def test_unauthorized_user_cannot_create_fbr_audit(self):
        self.client.force_login(
            self.owner,
            backend="django.contrib.auth.backends.ModelBackend",
        )

        response = self.post_clearance("clear")

        self.assertEqual(response.status_code, 403)
        self.assertFalse(
            models.FbrClearance.objects.filter(land=self.land).exists()
        )
        self.assertEqual(
            models.FbrClearanceAuditLog.objects.filter(
                land=self.land
            ).count(),
            0,
        )

    def test_audit_log_cannot_be_updated_or_deleted(self):
        self.post_clearance(
            "clear",
            remarks="Immutable audit test",
        )

        log = models.FbrClearanceAuditLog.objects.get(land=self.land)

        log.reason = "Attempted modification"

        with self.assertRaises(ValueError):
            log.save()

        with self.assertRaises(ValueError):
            log.delete()

        log.refresh_from_db()

        self.assertEqual(
            log.reason,
            "FBR Officer recorded clearance.",
        )


