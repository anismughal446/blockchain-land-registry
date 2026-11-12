from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse

from app import models


class BlockchainReconciliationGovernmentReadOnlyTests(TestCase):
    user_counter = 0

    def setUp(self):
        type(self).user_counter += 1
        self.suffix = str(type(self).user_counter)
        self.user_number = 0

        self.seller = self.create_user("seller")
        self.buyer = self.create_user("buyer")

        self.country = models.AdministrativeArea.objects.create(
            name="Test Pakistan " + self.suffix,
            code="RECON-PAK-" + self.suffix,
            area_type="country",
        )
        self.province = models.AdministrativeArea.objects.create(
            name="Test Province " + self.suffix,
            code="RECON-PROV-" + self.suffix,
            area_type="province",
            parent=self.country,
        )
        self.district = models.AdministrativeArea.objects.create(
            name="Test District " + self.suffix,
            code="RECON-DIST-" + self.suffix,
            area_type="district",
            parent=self.province,
        )
        self.other_district = models.AdministrativeArea.objects.create(
            name="Other District " + self.suffix,
            code="RECON-OTHER-" + self.suffix,
            area_type="district",
            parent=self.province,
        )

        self.land = self.create_land(with_area=self.district)

        self.request_record = models.Request.objects.create(
            sender=self.buyer,
            land=self.land,
            amount=100000,
            payment=True,
            status=True,
            offer_accept=True,
        )

        self.incident = self.create_incident()

    def create_user(self, label):
        self.user_number += 1
        number = (
            int(self.suffix) * 100
            + self.user_number
        )
        return models.User.objects.create_user(
            username="recon_{}_{}".format(label, self.suffix),
            password="test-password",
            cnic="{:013d}".format(number),
            wallet="0x" + "{:040x}".format(number),
        )

    def create_land(self, with_area):
        land = models.Land.objects.create(
            user=self.seller,
            area=272,
            address="Reconciliation test land",
            price=100000,
            survey_no="RECON-SURVEY-" + self.suffix,
            verfy=True,
            document="test-land-document.pdf",
        )

        if with_area is not None:
            models.OfficialLandRecord.objects.create(
                land=land,
                administrative_area=with_area,
                official_record_no="RECON-OFF-" + self.suffix,
                khasra_no="K-001",
                khata_no="KH-001",
                status="active",
            )

        return land

    def create_incident(self):
        number = int(self.suffix)
        return models.BlockchainReconciliationIncident.objects.create(
            request=self.request_record,
            land=self.land,
            previous_owner=self.seller,
            intended_new_owner=self.buyer,
            transaction_hash="0x" + "{:064x}".format(number),
            contract_address="0x" + "a" * 40,
            chain_id=1337,
            block_number=10,
            block_hash="0x" + "b" * 64,
            previous_owner_wallet=self.seller.wallet,
            intended_new_owner_wallet=self.buyer.wallet,
            reason_type="identity",
            failure_reason="Identity recheck requires manual review.",
        )

    def create_government_user(
        self,
        role,
        area=None,
        active=True,
        create_assignment=True,
    ):
        user = self.create_user(role.lower().replace(" ", "_"))

        group, _ = Group.objects.get_or_create(name=role)
        user.groups.add(group)

        if create_assignment:
            models.GovernmentStaffAssignment.objects.create(
                user=user,
                administrative_area=area or self.district,
                role=role,
                is_active=active,
            )

        return user

    def login_as(self, user):
        self.client.force_login(
            user,
            backend="django.contrib.auth.backends.ModelBackend",
        )

    def list_url(self):
        return reverse("blockchain-reconciliation-incidents")

    def detail_url(self):
        return reverse(
            "blockchain-reconciliation-incident-detail",
            kwargs={"pk": self.incident.pk},
        )

    def test_government_officer_can_view_assigned_incident(self):
        user = self.create_government_user("Government Officer")
        self.login_as(user)

        self.assertEqual(self.client.get(self.list_url()).status_code, 200)
        self.assertEqual(self.client.get(self.detail_url()).status_code, 200)

    def test_land_registrar_can_view_assigned_incident(self):
        user = self.create_government_user("Land Registrar")
        self.login_as(user)

        self.assertEqual(self.client.get(self.list_url()).status_code, 200)
        self.assertEqual(self.client.get(self.detail_url()).status_code, 200)

    def test_auditor_can_view_incident_read_only(self):
        user = self.create_government_user("Auditor")
        self.login_as(user)

        list_response = self.client.get(self.list_url())
        detail_response = self.client.get(self.detail_url())

        self.assertEqual(list_response.status_code, 200)
        self.assertEqual(detail_response.status_code, 200)
        self.assertContains(detail_response, "read-only")

        self.assertEqual(
            self.client.post(self.list_url()).status_code,
            405,
        )
        self.assertEqual(
            self.client.post(self.detail_url()).status_code,
            405,
        )

    def test_restricted_government_roles_cannot_view_incidents(self):
        for role in (
            "Patwari",
            "Kanungo",
            "Tehsildar",
            "Fard Officer",
        ):
            with self.subTest(role=role):
                user = self.create_government_user(role)
                self.login_as(user)

                self.assertEqual(
                    self.client.get(self.list_url()).status_code,
                    403,
                )
                self.assertEqual(
                    self.client.get(self.detail_url()).status_code,
                    403,
                )

    def test_role_group_without_assignment_sees_no_incidents(self):
        user = self.create_government_user(
            "Government Officer",
            create_assignment=False,
        )
        self.login_as(user)

        response = self.client.get(self.list_url())
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, self.incident.transaction_hash)
        self.assertEqual(self.client.get(self.detail_url()).status_code, 404)

    def test_inactive_assignment_sees_no_incidents(self):
        user = self.create_government_user(
            "Government Officer",
            active=False,
        )
        self.login_as(user)

        response = self.client.get(self.list_url())
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, self.incident.transaction_hash)
        self.assertEqual(self.client.get(self.detail_url()).status_code, 404)

    def test_assignment_to_other_district_sees_no_incidents(self):
        user = self.create_government_user(
            "Land Registrar",
            area=self.other_district,
        )
        self.login_as(user)

        response = self.client.get(self.list_url())
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, self.incident.transaction_hash)
        self.assertEqual(self.client.get(self.detail_url()).status_code, 404)

    def test_missing_official_area_mapping_fails_closed(self):
        self.incident.delete()

        self.land.official_record.delete()

        self.incident = self.create_incident()

        user = self.create_government_user("Government Officer")
        self.login_as(user)

        response = self.client.get(self.list_url())
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, self.incident.transaction_hash)
        self.assertEqual(self.client.get(self.detail_url()).status_code, 404)

    def test_superuser_can_view_incident_without_area_mapping(self):
        self.land.official_record.delete()

        superuser = self.create_user("superuser")
        superuser.is_staff = True
        superuser.is_superuser = True
        superuser.save(update_fields=["is_staff", "is_superuser"])

        self.login_as(superuser)

        self.assertEqual(self.client.get(self.list_url()).status_code, 200)
        self.assertEqual(self.client.get(self.detail_url()).status_code, 200)

    def test_unauthenticated_user_is_redirected_to_login(self):
        self.assertEqual(self.client.get(self.list_url()).status_code, 302)
        self.assertEqual(self.client.get(self.detail_url()).status_code, 302)

    def test_get_requests_do_not_modify_incident_or_event_history(self):
        user = self.create_government_user("Government Officer")
        self.login_as(user)

        original_status = self.incident.status
        original_event_count = (
            models.BlockchainReconciliationEvent.objects
            .filter(incident=self.incident)
            .count()
        )

        self.client.get(self.list_url())
        self.client.get(self.detail_url())

        self.incident.refresh_from_db()

        self.assertEqual(self.incident.status, original_status)
        self.assertEqual(
            models.BlockchainReconciliationEvent.objects
            .filter(incident=self.incident)
            .count(),
            original_event_count,
        )

    def claim_url(self):
        return reverse(
            "blockchain-reconciliation-incident-claim",
            kwargs={"pk": self.incident.pk},
        )

    def test_government_officer_can_claim_pending_incident(self):
        reviewer = self.create_government_user("Government Officer")
        self.login_as(reviewer)

        original_owner_id = self.land.user_id
        response = self.client.post(self.claim_url())

        self.assertEqual(response.status_code, 302)

        self.incident.refresh_from_db()
        self.land.refresh_from_db()

        self.assertEqual(self.incident.status, "under_review")
        self.assertEqual(self.incident.reviewed_by_id, reviewer.id)
        self.assertIsNotNone(self.incident.reviewed_at)
        self.assertEqual(self.land.user_id, original_owner_id)

        event = models.BlockchainReconciliationEvent.objects.get(
            incident=self.incident,
            action="claimed",
        )
        self.assertEqual(event.actor_id, reviewer.id)
        self.assertEqual(event.actor_role, "Government Officer")
        self.assertEqual(event.previous_status, "pending")
        self.assertEqual(event.new_status, "under_review")
        self.assertEqual(
            event.reference,
            self.incident.transaction_hash,
        )

    def test_land_registrar_can_claim_pending_incident(self):
        reviewer = self.create_government_user("Land Registrar")
        self.login_as(reviewer)

        response = self.client.post(self.claim_url())

        self.assertEqual(response.status_code, 302)
        self.incident.refresh_from_db()
        self.assertEqual(self.incident.status, "under_review")
        self.assertEqual(self.incident.reviewed_by_id, reviewer.id)

        event = models.BlockchainReconciliationEvent.objects.get(
            incident=self.incident,
            action="claimed",
        )
        self.assertEqual(event.actor_role, "Land Registrar")

    def test_auditor_cannot_claim_incident(self):
        reviewer = self.create_government_user("Auditor")
        self.login_as(reviewer)

        response = self.client.post(self.claim_url())

        self.assertEqual(response.status_code, 404)
        self.incident.refresh_from_db()
        self.assertEqual(self.incident.status, "pending")
        self.assertFalse(
            models.BlockchainReconciliationEvent.objects.filter(
                incident=self.incident,
                action="claimed",
            ).exists()
        )

    def test_restricted_government_roles_cannot_claim(self):
        for role in (
            "Patwari",
            "Kanungo",
            "Tehsildar",
            "Fard Officer",
        ):
            with self.subTest(role=role):
                reviewer = self.create_government_user(role)
                self.login_as(reviewer)

                response = self.client.post(self.claim_url())
                self.assertEqual(response.status_code, 404)

                self.incident.refresh_from_db()
                self.assertEqual(self.incident.status, "pending")

    def test_government_role_without_assignment_cannot_claim(self):
        reviewer = self.create_government_user(
            "Government Officer",
            create_assignment=False,
        )
        self.login_as(reviewer)

        self.assertEqual(self.client.post(self.claim_url()).status_code, 404)
        self.incident.refresh_from_db()
        self.assertEqual(self.incident.status, "pending")

    def test_inactive_assignment_cannot_claim(self):
        reviewer = self.create_government_user(
            "Government Officer",
            active=False,
        )
        self.login_as(reviewer)

        self.assertEqual(self.client.post(self.claim_url()).status_code, 404)
        self.incident.refresh_from_db()
        self.assertEqual(self.incident.status, "pending")

    def test_other_district_assignment_cannot_claim(self):
        reviewer = self.create_government_user(
            "Land Registrar",
            area=self.other_district,
        )
        self.login_as(reviewer)

        self.assertEqual(self.client.post(self.claim_url()).status_code, 404)
        self.incident.refresh_from_db()
        self.assertEqual(self.incident.status, "pending")

    def test_second_reviewer_cannot_claim_already_claimed_incident(self):
        first_reviewer = self.create_government_user("Government Officer")
        second_reviewer = self.create_government_user("Land Registrar")

        self.login_as(first_reviewer)
        first_response = self.client.post(self.claim_url())
        self.assertEqual(first_response.status_code, 302)

        self.login_as(second_reviewer)
        second_response = self.client.post(self.claim_url())
        self.assertEqual(second_response.status_code, 409)

        self.incident.refresh_from_db()
        self.assertEqual(self.incident.status, "under_review")
        self.assertEqual(self.incident.reviewed_by_id, first_reviewer.id)
        self.assertEqual(
            models.BlockchainReconciliationEvent.objects.filter(
                incident=self.incident,
                action="claimed",
            ).count(),
            1,
        )

    def test_same_reviewer_repeated_claim_does_not_duplicate_event(self):
        reviewer = self.create_government_user("Government Officer")
        self.login_as(reviewer)

        first_response = self.client.post(self.claim_url())
        self.assertEqual(first_response.status_code, 302)

        second_response = self.client.post(self.claim_url())
        self.assertEqual(second_response.status_code, 302)

        self.assertEqual(
            models.BlockchainReconciliationEvent.objects.filter(
                incident=self.incident,
                action="claimed",
            ).count(),
            1,
        )

    def test_claim_endpoint_rejects_get(self):
        reviewer = self.create_government_user("Government Officer")
        self.login_as(reviewer)

        response = self.client.get(self.claim_url())
        self.assertEqual(response.status_code, 405)

        self.incident.refresh_from_db()
        self.assertEqual(self.incident.status, "pending")

    def test_superuser_without_government_assignment_cannot_claim(self):
        superuser = self.create_user("claim_superuser")
        superuser.is_staff = True
        superuser.is_superuser = True
        superuser.save(update_fields=["is_staff", "is_superuser"])
        self.login_as(superuser)

        response = self.client.post(self.claim_url())
        self.assertEqual(response.status_code, 403)

        self.incident.refresh_from_db()
        self.assertEqual(self.incident.status, "pending")

