from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse

from app import models


class MortgageAuditTests(TestCase):
    def setUp(self):
        self.bank_group = Group.objects.create(name="Bank Officer")

        self.officer = self.make_user(
            "mortgage_audit_officer", "4444444444444", "4"
        )
        self.officer.groups.add(self.bank_group)

        models.BankOfficerAssignment.objects.create(
            user=self.officer,
            bank_name="Mortgage Audit Bank",
        )

        self.other_officer = self.make_user(
            "mortgage_audit_other", "5555555555555", "5"
        )
        self.other_officer.groups.add(self.bank_group)

        models.BankOfficerAssignment.objects.create(
            user=self.other_officer,
            bank_name="Other Audit Bank",
        )

        self.url = reverse("bank-mortgages")

    def make_user(self, username, cnic, wallet_digit):
        return models.User.objects.create_user(
            username=username,
            password="test-password",
            cnic=cnic,
            wallet="0x" + wallet_digit * 40,
        )

    def make_land(self, survey_no):
        return models.Land.objects.create(
            user=self.officer,
            area=272,
            address="Mortgage audit test property",
            price=500000,
            survey_no=survey_no,
            document="mortgage-audit-test.pdf",
        )

    def create_mortgage(self, survey_no):
        land = self.make_land(survey_no)
        mortgage = models.Mortgage.objects.create(
            land=land,
            bank_name="Mortgage Audit Bank",
            loan_amount=Decimal("150000.00"),
            created_by=self.officer,
        )
        return land, mortgage

    def test_create_audit_preserves_all_blockchain_results(self):
        for index, result in enumerate((True, False, None), start=1):
            with self.subTest(blockchain_result=result):
                survey_no = f"MORT-AUD-CREATE-{index}"
                land = self.make_land(survey_no)

                self.client.force_login(self.officer)
                with patch(
                    "app.chain_freeze.freeze_land",
                    return_value=result,
                ) as freeze:
                    response = self.client.post(self.url, {
                        "action": "create",
                        "survey_no": survey_no,
                        "loan_amount": "150000.00",
                    })

                self.assertEqual(response.status_code, 302)
                freeze.assert_called_once()

                mortgage = models.Mortgage.objects.get(land=land)
                audit = models.MortgageAuditLog.objects.get(
                    mortgage=mortgage
                )

                self.assertEqual(audit.action, "created")
                self.assertEqual(audit.performed_by, self.officer)
                self.assertEqual(audit.bank_name_snapshot, "Mortgage Audit Bank")
                self.assertEqual(
                    audit.loan_amount_snapshot,
                    Decimal("150000.00"),
                )
                self.assertEqual(audit.previous_status, "")
                self.assertEqual(audit.new_status, "active")
                self.assertEqual(audit.blockchain_action, "freeze")
                self.assertIs(audit.blockchain_result, result)

    def test_release_audit_preserves_all_blockchain_results(self):
        for index, result in enumerate((True, False, None), start=1):
            with self.subTest(blockchain_result=result):
                land, mortgage = self.create_mortgage(
                    f"MORT-AUD-RELEASE-{index}"
                )

                self.client.force_login(self.officer)
                with patch(
                    "app.chain_freeze.unfreeze_land",
                    return_value=result,
                ) as unfreeze:
                    response = self.client.post(self.url, {
                        "action": "release",
                        "mortgage_id": mortgage.pk,
                    })

                self.assertEqual(response.status_code, 302)
                unfreeze.assert_called_once_with(land)

                mortgage.refresh_from_db()
                self.assertEqual(mortgage.status, "released")
                self.assertEqual(mortgage.released_by, self.officer)
                self.assertTrue(mortgage.noc_number.startswith("NOC-"))

                audit = models.MortgageAuditLog.objects.get(
                    mortgage=mortgage
                )
                self.assertEqual(audit.action, "released")
                self.assertEqual(audit.performed_by, self.officer)
                self.assertEqual(audit.previous_status, "active")
                self.assertEqual(audit.new_status, "released")
                self.assertEqual(audit.bank_name_snapshot, "Mortgage Audit Bank")
                self.assertEqual(
                    audit.loan_amount_snapshot,
                    Decimal("150000.00"),
                )
                self.assertEqual(audit.noc_number_snapshot, mortgage.noc_number)
                self.assertIsNotNone(audit.released_at_snapshot)
                self.assertEqual(audit.blockchain_action, "unfreeze")
                self.assertIs(audit.blockchain_result, result)

    def test_unassigned_user_cannot_create_mortgage_or_audit(self):
        unassigned = self.make_user(
            "mortgage_audit_unassigned", "6666666666666", "6"
        )
        land = self.make_land("MORT-AUD-UNASSIGNED")

        self.client.force_login(unassigned)
        with patch("app.chain_freeze.freeze_land") as freeze:
            response = self.client.post(self.url, {
                "action": "create",
                "survey_no": land.survey_no,
                "loan_amount": "100000.00",
            })

        self.assertEqual(response.status_code, 403)
        self.assertFalse(
            models.Mortgage.objects.filter(land=land).exists()
        )
        self.assertFalse(models.MortgageAuditLog.objects.exists())
        freeze.assert_not_called()

    def test_officer_cannot_release_another_banks_mortgage_or_create_audit(self):
        other_land = models.Land.objects.create(
            user=self.other_officer,
            area=272,
            address="Other bank property",
            price=500000,
            survey_no="MORT-AUD-OTHER-BANK",
            document="other-bank-test.pdf",
        )
        other_mortgage = models.Mortgage.objects.create(
            land=other_land,
            bank_name="Other Audit Bank",
            loan_amount=Decimal("200000.00"),
            created_by=self.other_officer,
        )

        self.client.force_login(self.officer)
        with patch("app.chain_freeze.unfreeze_land") as unfreeze:
            response = self.client.post(self.url, {
                "action": "release",
                "mortgage_id": other_mortgage.pk,
            })

        self.assertEqual(response.status_code, 302)

        other_mortgage.refresh_from_db()
        self.assertEqual(other_mortgage.status, "active")
        self.assertFalse(models.MortgageAuditLog.objects.exists())
        unfreeze.assert_not_called()

    def test_mortgage_audit_log_is_immutable(self):
        land, mortgage = self.create_mortgage("MORT-AUD-IMMUTABLE")

        audit = models.MortgageAuditLog.objects.create(
            mortgage=mortgage,
            land=land,
            performed_by=self.officer,
            action="created",
            reason="Immutability test.",
            bank_name_snapshot=mortgage.bank_name,
            loan_amount_snapshot=mortgage.loan_amount,
            previous_status="",
            new_status="active",
            blockchain_action="freeze",
            blockchain_result=True,
        )

        audit.reason = "Modified reason."

        with self.assertRaises(ValueError):
            audit.save()

        with self.assertRaises(ValueError):
            audit.delete()

        audit.refresh_from_db()
        self.assertEqual(audit.reason, "Immutability test.")
