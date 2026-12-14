from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse

from app.models import (
    User,
    AdministrativeArea,
    GovernmentStaffAssignment,
    BankOfficerAssignment,
)


class PortalLoginAuthorizationTests(TestCase):
    password = "PortalSecurity!938"

    def create_user(self, username, superuser=False):
        user = User.objects.create_user(
            username=username,
            password=self.password,
            wallet="portal-wallet-" + username,
        )

        if superuser:
            user.is_superuser = True
            user.is_staff = True
            user.save(update_fields=["is_superuser", "is_staff"])

        return user

    def add_group(self, user, role):
        group, _ = Group.objects.get_or_create(name=role)
        user.groups.add(group)

    def create_patwari(self, username, active=True):
        user = self.create_user(username)
        self.add_group(user, "Patwari")

        area = AdministrativeArea.objects.create(
            name="Portal Test District " + username,
            code="PORTAL-" + username.upper(),
            area_type="district",
            is_active=True,
        )

        GovernmentStaffAssignment.objects.create(
            user=user,
            administrative_area=area,
            role="Patwari",
            is_active=active,
        )

        return user

    def login_with_portal(self, user, portal):
        return self.client.post(
            reverse("login"),
            {
                "username": user.username,
                "password": self.password,
                "portal": portal,
            },
        )

    def test_citizen_cannot_select_admin_portal_during_login(self):
        user = self.create_user("portal_citizen_admin_forgery")

        response = self.login_with_portal(user, "admin")

        self.assertRedirects(
            response,
            reverse("citizen-portal"),
            fetch_redirect_response=False,
        )

    def test_superuser_cannot_be_redirected_to_citizen_portal(self):
        user = self.create_user("portal_superuser", superuser=True)

        response = self.login_with_portal(user, "citizen")

        self.assertRedirects(
            response,
            reverse("system-admin-portal"),
            fetch_redirect_response=False,
        )

    def test_assigned_patwari_can_select_patwari_portal(self):
        user = self.create_patwari("portal_assigned_patwari")

        response = self.login_with_portal(user, "patwari")

        self.assertRedirects(
            response,
            reverse("patwari-portal"),
            fetch_redirect_response=False,
        )

    def test_patwari_without_active_assignment_is_denied(self):
        user = self.create_patwari(
            "portal_unassigned_patwari",
            active=False,
        )

        response = self.login_with_portal(user, "patwari")

        self.assertRedirects(
            response,
            reverse("portal-access-denied"),
            fetch_redirect_response=False,
        )

    def test_bank_officer_requires_active_bank_assignment(self):
        user = self.create_user("portal_unassigned_bank")
        self.add_group(user, "Bank Officer")

        response = self.login_with_portal(user, "bank")

        self.assertRedirects(
            response,
            reverse("portal-access-denied"),
            fetch_redirect_response=False,
        )

    def test_assigned_bank_officer_can_select_bank_portal(self):
        user = self.create_user("portal_assigned_bank")
        self.add_group(user, "Bank Officer")

        BankOfficerAssignment.objects.create(
            user=user,
            bank_name="Portal Test Bank",
            is_active=True,
        )

        response = self.login_with_portal(user, "bank")

        self.assertRedirects(
            response,
            reverse("bank-portal"),
            fetch_redirect_response=False,
        )

    def test_fbr_officer_can_select_fbr_portal(self):
        user = self.create_user("portal_fbr_officer")
        self.add_group(user, "FBR Officer")

        response = self.login_with_portal(user, "fbr")

        self.assertRedirects(
            response,
            reverse("fbr-portal"),
            fetch_redirect_response=False,
        )


class DirectPortalAccessSecurityTests(TestCase):
    def create_user(self, username):
        return User.objects.create_user(
            username=username,
            password="PortalSecurity!938",
            wallet="direct-portal-wallet-" + username,
        )

    def test_citizen_cannot_open_patwari_portal_directly(self):
        user = self.create_user("direct_portal_citizen")
        self.client.force_login(user)

        response = self.client.get(reverse("patwari-portal"))

        self.assertEqual(response.status_code, 403)

    def test_patwari_without_active_assignment_cannot_open_portal(self):
        user = self.create_user("direct_portal_unassigned_patwari")
        group, _ = Group.objects.get_or_create(name="Patwari")
        user.groups.add(group)
        self.client.force_login(user)

        response = self.client.get(reverse("patwari-portal"))

        self.assertEqual(response.status_code, 403)
