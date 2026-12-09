from datetime import date
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse

from app import models
from app.tax import assess_request


class TaxAssessmentAuditTests(TestCase):

    def setUp(self):
        self.seller = models.User.objects.create_user(
            username="audit_tax_seller",
            password="test-password",
            cnic="4111111111111",
            wallet="0x" + "1" * 40,
        )

        self.buyer = models.User.objects.create_user(
            username="audit_tax_buyer",
            password="test-password",
            cnic="4222222222222",
            wallet="0x" + "2" * 40,
        )

        self.other_user = models.User.objects.create_user(
            username="audit_tax_other",
            password="test-password",
            cnic="4333333333333",
            wallet="0x" + "3" * 40,
        )

        self.land = models.Land.objects.create(
            user=self.seller,
            area=272,
            address="Tax Audit Test Property",
            price=100000,
            survey_no="AUDIT-TAX-TEST-001",
            document="test-tax-audit.pdf",
        )

        self.land_request = models.Request.objects.create(
            sender=self.buyer,
            land=self.land,
            amount=100000,
            payment=True,
            offer_accept=True,
        )

        self.config = models.TaxRateConfig.objects.create(
            name="Tax Audit Test Configuration",
            effective_from=date.today(),
            is_active=True,
        )

    def test_assessment_creation_creates_audit_snapshot(self):
        assessment = assess_request(self.land_request)

        self.assertIsNotNone(assessment)

        logs = models.TaxAssessmentAuditLog.objects.filter(
            assessment=assessment
        )

        self.assertEqual(logs.count(), 1)

        log = logs.get()
        self.assertEqual(log.action, "created")
        self.assertEqual(log.land_id, self.land.pk)
        self.assertEqual(log.psid_snapshot, assessment.psid)
        self.assertEqual(
            log.snapshot_declared_value,
            assessment.declared_value,
        )
        self.assertEqual(log.previous_paid, False)
        self.assertEqual(log.new_paid, False)
        self.assertIsNone(log.performed_by)

    def test_repeated_assessment_call_does_not_duplicate_audit(self):
        first = assess_request(self.land_request)
        second = assess_request(self.land_request)

        self.assertEqual(first.pk, second.pk)
        self.assertEqual(
            models.TaxAssessment.objects.filter(
                request=self.land_request
            ).count(),
            1,
        )
        self.assertEqual(
            models.TaxAssessmentAuditLog.objects.filter(
                assessment=first
            ).count(),
            1,
        )

    def test_successful_demo_payment_creates_paid_audit(self):
        assessment = assess_request(self.land_request)

        self.client.force_login(self.buyer)

        response = self.client.post(
            reverse("pay-tax-assessment", args=[assessment.pk])
        )

        self.assertEqual(response.status_code, 302)

        assessment.refresh_from_db()
        self.assertTrue(assessment.paid)
        self.assertIsNotNone(assessment.paid_at)

        logs = models.TaxAssessmentAuditLog.objects.filter(
            assessment=assessment
        ).order_by("created_at", "pk")

        self.assertEqual(logs.count(), 2)

        payment_log = logs.get(action="paid")
        self.assertEqual(payment_log.performed_by, self.buyer)
        self.assertFalse(payment_log.previous_paid)
        self.assertTrue(payment_log.new_paid)
        self.assertEqual(payment_log.psid_snapshot, assessment.psid)
        self.assertIsNotNone(payment_log.paid_at_snapshot)
        self.assertIn("Demo payment", payment_log.reason)

    def test_unauthorized_user_cannot_pay_or_create_paid_audit(self):
        assessment = assess_request(self.land_request)

        self.client.force_login(self.other_user)

        response = self.client.post(
            reverse("pay-tax-assessment", args=[assessment.pk])
        )

        self.assertEqual(response.status_code, 302)

        assessment.refresh_from_db()
        self.assertFalse(assessment.paid)

        self.assertEqual(
            models.TaxAssessmentAuditLog.objects.filter(
                assessment=assessment
            ).count(),
            1,
        )

        self.assertFalse(
            models.TaxAssessmentAuditLog.objects.filter(
                assessment=assessment,
                action="paid",
            ).exists()
        )

    def test_already_paid_assessment_does_not_create_duplicate_payment_audit(self):
        assessment = assess_request(self.land_request)

        self.client.force_login(self.buyer)

        payment_url = reverse(
            "pay-tax-assessment",
            args=[assessment.pk],
        )

        first_response = self.client.post(payment_url)
        self.assertEqual(first_response.status_code, 302)

        second_response = self.client.post(payment_url)
        self.assertEqual(second_response.status_code, 302)

        assessment.refresh_from_db()
        self.assertTrue(assessment.paid)

        self.assertEqual(
            models.TaxAssessmentAuditLog.objects.filter(
                assessment=assessment,
                action="paid",
            ).count(),
            1,
        )

    def test_audit_log_cannot_be_updated_or_deleted(self):
        assessment = assess_request(self.land_request)

        log = models.TaxAssessmentAuditLog.objects.get(
            assessment=assessment,
            action="created",
        )

        log.reason = "Attempted modification"

        with self.assertRaises(ValueError):
            log.save()

        with self.assertRaises(ValueError):
            log.delete()

        log.refresh_from_db()

        self.assertEqual(
            log.reason,
            "Tax assessment generated by the application.",
        )
