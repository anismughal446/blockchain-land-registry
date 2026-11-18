from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse

from app import models
from app.mortgage import bank_name_for_user, is_bank_officer


class BankMortgageSecurityTests(TestCase):
    def setUp(self):
        self.bank_group = Group.objects.create(name="Bank Officer")

        self.officer_a = self.make_user("bank_test_a", "1111111111111", "1")
        self.officer_b = self.make_user("bank_test_b", "2222222222222", "2")

        self.officer_a.groups.add(self.bank_group)
        self.officer_b.groups.add(self.bank_group)

        models.BankOfficerAssignment.objects.create(
            user=self.officer_a,
            bank_name="Test National Bank",
        )
        models.BankOfficerAssignment.objects.create(
            user=self.officer_b,
            bank_name="Test Commercial Bank",
        )

        self.land_a = self.make_land(self.officer_a, "BANK-TEST-A-001")
        self.land_b = self.make_land(self.officer_b, "BANK-TEST-B-001")

        self.mortgage_a = models.Mortgage.objects.create(
            land=self.land_a,
            bank_name="Test National Bank",
            loan_amount=Decimal("100000.00"),
            created_by=self.officer_a,
        )
        self.mortgage_b = models.Mortgage.objects.create(
            land=self.land_b,
            bank_name="Test Commercial Bank",
            loan_amount=Decimal("200000.00"),
            created_by=self.officer_b,
        )

        self.url = reverse("bank-mortgages")

    def make_user(self, username, cnic, wallet_digit):
        return models.User.objects.create_user(
            username=username,
            password="test-password",
            cnic=cnic,
            wallet="0x" + wallet_digit * 40,
        )

    def make_land(self, owner, survey_no):
        return models.Land.objects.create(
            user=owner,
            area=272,
            address="Bank security test property",
            price=500000,
            survey_no=survey_no,
            document="bank-security-test.pdf",
        )

    def test_bank_officer_requires_active_assignment(self):
        unassigned = self.make_user(
            "bank_test_unassigned", "3333333333333", "3"
        )
        unassigned.groups.add(self.bank_group)

        self.assertFalse(is_bank_officer(unassigned))
        self.assertIsNone(bank_name_for_user(unassigned))

        self.client.force_login(unassigned)
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 403)

    def test_officer_only_sees_mortgages_for_assigned_bank(self):
        self.client.force_login(self.officer_a)
        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        mortgages = list(response.context["mortgages"])

        self.assertEqual([m.pk for m in mortgages], [self.mortgage_a.pk])
        self.assertNotIn(self.mortgage_b.pk, [m.pk for m in mortgages])

    def test_officer_cannot_release_another_banks_mortgage(self):
        self.client.force_login(self.officer_a)

        response = self.client.post(self.url, {
            "action": "release",
            "mortgage_id": self.mortgage_b.pk,
        })

        self.assertEqual(response.status_code, 302)

        self.mortgage_b.refresh_from_db()
        self.assertEqual(self.mortgage_b.status, "active")
        self.assertIsNone(self.mortgage_b.released_by)

    @patch("app.chain_freeze.freeze_land", return_value=True)
    def test_officer_creation_uses_assigned_bank_not_posted_bank(self, freeze):
        self.make_land(self.officer_a, "BANK-TEST-A-NEW")
        self.client.force_login(self.officer_a)

        response = self.client.post(self.url, {
            "action": "create",
            "survey_no": "BANK-TEST-A-NEW",
            "bank_name": "Fake Other Bank",
            "loan_amount": "150000.00",
        })

        self.assertEqual(response.status_code, 302)

        mortgage = models.Mortgage.objects.get(
            land__survey_no="BANK-TEST-A-NEW"
        )
        self.assertEqual(mortgage.bank_name, "Test National Bank")
        self.assertEqual(mortgage.created_by, self.officer_a)
        freeze.assert_called_once()

    @patch("app.chain_freeze.unfreeze_land")
    def test_officer_can_release_own_banks_mortgage(self, unfreeze):
        self.client.force_login(self.officer_a)

        response = self.client.post(self.url, {
            "action": "release",
            "mortgage_id": self.mortgage_a.pk,
        })

        self.assertEqual(response.status_code, 302)

        self.mortgage_a.refresh_from_db()
        self.assertEqual(self.mortgage_a.status, "released")
        self.assertEqual(self.mortgage_a.released_by, self.officer_a)
        self.assertTrue(self.mortgage_a.noc_number.startswith("NOC-"))
        unfreeze.assert_called_once_with(self.land_a)

    @patch("app.chain_freeze.freeze_land", return_value=True)
    def test_second_active_mortgage_for_same_land_is_blocked(self, freeze):
        self.client.force_login(self.officer_a)

        response = self.client.post(self.url, {
            "action": "create",
            "survey_no": self.land_a.survey_no,
            "loan_amount": "250000.00",
        })

        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            models.Mortgage.objects.filter(
                land=self.land_a,
                status="active",
            ).count(),
            1,
        )
        freeze.assert_not_called()
