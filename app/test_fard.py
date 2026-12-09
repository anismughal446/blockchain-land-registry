from io import BytesIO
from datetime import timedelta
import tempfile

from django.contrib.auth.models import Group
from django.core.files.base import ContentFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from unittest.mock import patch

from app import models


class FardWorkflowTests(TestCase):

    user_counter = 0

    def setUp(self):
        self.user_counter += 1
        self._created_user_counter = 0
        suffix = str(self.user_counter)

        self.citizen = self.create_user(
            "fard_citizen_" + suffix
        )

        self.country = models.AdministrativeArea.objects.create(
            name="Test Pakistan " + suffix,
            code="TEST-PAK-" + suffix,
            area_type="country",
        )

        self.province = models.AdministrativeArea.objects.create(
            name="Test Province " + suffix,
            code="TEST-PROV-" + suffix,
            area_type="province",
            parent=self.country,
        )

        self.district = models.AdministrativeArea.objects.create(
            name="Test District " + suffix,
            code="TEST-DIST-" + suffix,
            area_type="district",
            parent=self.province,
        )

        self.other_district = models.AdministrativeArea.objects.create(
            name="Other District " + suffix,
            code="OTHER-DIST-" + suffix,
            area_type="district",
            parent=self.province,
        )

        self.land = self.create_land(
            owner=self.citizen,
            area=self.district,
            survey_no="FARD-SURVEY-" + suffix,
        )

    def create_user(self, username):
        self._created_user_counter += 1
        number = self._created_user_counter

        return models.User.objects.create_user(
            username=username,
            password="test-password",
            cnic=f"{number:013d}",
            wallet="0x" + f"{number:040x}",
        )

    def create_land(self, owner, area, survey_no):
        land = models.Land.objects.create(
            user=owner,
            area=272,
            address="Test land address",
            price=100000,
            survey_no=survey_no,
            verfy=True,
            document="test-land-document.pdf",
        )

        models.OfficialLandRecord.objects.create(
            land=land,
            administrative_area=area,
            official_record_no="OFF-" + survey_no,
            khasra_no="K-001",
            khata_no="KH-001",
            status="active",
            government_verified=True,
        )

        return land

    def create_government_user(self, role, area=None):
        suffix = str(self.user_counter) + "-" + role.replace(" ", "-")

        user = self.create_user("gov_" + suffix)

        group, _ = Group.objects.get_or_create(name=role)
        user.groups.add(group)

        models.GovernmentStaffAssignment.objects.create(
            user=user,
            administrative_area=area or self.district,
            role=role,
            is_active=True,
        )

        return user

    def create_fard_request(self, status="pending"):
        return models.FardRequest.objects.create(
            applicant=self.citizen,
            land=self.land,
            request_no="REQ-" + str(self.user_counter) + "-" + status,
            purpose="Ownership Record",
            status=status,
        )

    def create_government_parcel(self, land=None, verified=True, status="active"):
        land = land or self.land
        return models.GovernmentLandParcel.objects.create(
            official_parcel_no="PARCEL-" + str(land.pk),
            administrative_area=self.district,
            khasra_no="K-001",
            khata_no="KH-001",
            status=status,
            government_verified=verified,
            application_land=land,
        )

    def create_issued_fard(self, request=None):
        if request is None:
            request = self.create_fard_request(status="issued")

        return models.Fard.objects.create(
            fard_no="FARD-" + str(self.user_counter),
            request=request,
            land=self.land,
            owner=self.citizen,
            blockchain_tx_hash="0x" + "a" * 64,
            is_verified=True,
        )

    # -----------------------------------------------------
    # CITIZEN REQUEST TESTS
    # -----------------------------------------------------

    def test_unauthenticated_user_cannot_request_fard(self):
        response = self.client.post(
            reverse("request-fard"),
            {"land_id": self.land.id},
        )

        self.assertEqual(response.status_code, 302)
        self.assertFalse(
            models.FardRequest.objects.filter(
                land=self.land
            ).exists()
        )

    def test_citizen_can_request_fard_for_own_verified_land(self):
        self.client.force_login(self.citizen)

        response = self.client.post(
            reverse("request-fard"),
            {
                "land_id": self.land.id,
                "purpose": "  Bank loan verification  ",
            },
        )

        self.assertEqual(response.status_code, 302)

        fard_request = models.FardRequest.objects.get(
            applicant=self.citizen,
            land=self.land,
        )

        self.assertEqual(fard_request.status, "pending")
        self.assertEqual(
            fard_request.purpose,
            "Bank loan verification",
        )
        self.assertTrue(fard_request.request_no.startswith("FARD-"))

    def test_citizen_cannot_request_unverified_land(self):
        self.land.verfy = False
        self.land.save(update_fields=["verfy"])

        self.client.force_login(self.citizen)

        self.client.post(
            reverse("request-fard"),
            {"land_id": self.land.id},
        )

        self.assertFalse(
            models.FardRequest.objects.filter(
                land=self.land
            ).exists()
        )

    def test_citizen_cannot_request_another_users_land(self):
        another_user = self.create_user("another_land_owner")

        another_land = self.create_land(
            owner=another_user,
            area=self.district,
            survey_no="ANOTHER-OWNER-LAND",
        )

        self.client.force_login(self.citizen)

        self.client.post(
            reverse("request-fard"),
            {"land_id": another_land.id},
        )

        self.assertFalse(
            models.FardRequest.objects.filter(
                land=another_land
            ).exists()
        )

    def test_duplicate_active_fard_request_is_blocked(self):
        existing = self.create_fard_request(status="pending")

        self.client.force_login(self.citizen)

        self.client.post(
            reverse("request-fard"),
            {"land_id": self.land.id},
        )

        self.assertEqual(
            models.FardRequest.objects.filter(
                applicant=self.citizen,
                land=self.land,
            ).count(),
            1,
        )

        existing.refresh_from_db()
        self.assertEqual(existing.status, "pending")

    # -----------------------------------------------------
    # GOVERNMENT REVIEW AND DECISION TESTS
    # -----------------------------------------------------

    def test_government_officer_can_move_pending_request_to_review(self):
        officer = self.create_government_user("Government Officer")
        fard_request = self.create_fard_request()

        self.client.force_login(officer)

        response = self.client.post(
            reverse("government-fard-review"),
            {
                "request_id": fard_request.id,
                "government_remarks": "  Documents checked  ",
            },
        )

        self.assertEqual(response.status_code, 302)

        fard_request.refresh_from_db()

        self.assertEqual(fard_request.status, "under_review")
        self.assertEqual(
            fard_request.government_remarks,
            "Documents checked",
        )
        self.assertIsNotNone(fard_request.reviewed_at)

    def test_government_officer_without_matching_area_is_denied(self):
        officer = self.create_government_user(
            "Government Officer",
            area=self.other_district,
        )

        fard_request = self.create_fard_request()

        self.client.force_login(officer)

        response = self.client.post(
            reverse("government-fard-review"),
            {"request_id": fard_request.id},
        )

        self.assertEqual(response.status_code, 403)

        fard_request.refresh_from_db()
        self.assertEqual(fard_request.status, "pending")

    def test_non_government_user_cannot_review_request(self):
        fard_request = self.create_fard_request()

        self.client.force_login(self.citizen)

        response = self.client.post(
            reverse("government-fard-review"),
            {"request_id": fard_request.id},
        )

        self.assertEqual(response.status_code, 403)

        fard_request.refresh_from_db()
        self.assertEqual(fard_request.status, "pending")

    def test_government_officer_can_approve_request_under_review(self):
        officer = self.create_government_user("Government Officer")
        fard_request = self.create_fard_request(
            status="under_review"
        )

        self.client.force_login(officer)

        response = self.client.post(
            reverse("government-fard-decision"),
            {
                "request_id": fard_request.id,
                "decision": "approved",
                "government_remarks": "Approved after review",
            },
        )

        self.assertEqual(response.status_code, 302)

        fard_request.refresh_from_db()

        self.assertEqual(fard_request.status, "approved")
        self.assertEqual(
            fard_request.government_remarks,
            "Approved after review",
        )

    def test_pending_request_cannot_be_approved_directly(self):
        officer = self.create_government_user("Government Officer")
        fard_request = self.create_fard_request(status="pending")

        self.client.force_login(officer)

        self.client.post(
            reverse("government-fard-decision"),
            {
                "request_id": fard_request.id,
                "decision": "approved",
            },
        )

        fard_request.refresh_from_db()
        self.assertEqual(fard_request.status, "pending")

    # -----------------------------------------------------
    # FARD ISSUANCE TESTS
    # -----------------------------------------------------

    def test_fard_issuance_rejects_unverified_official_record(self):
        officer = self.create_government_user("Fard Officer")
        fard_request = self.create_fard_request(status="approved")

        record = self.land.official_record
        record.government_verified = False
        record.save(update_fields=["government_verified"])

        with patch("app.views.register_fard") as register_mock:
            self.client.force_login(officer)
            self.client.post(
                reverse("government-fard-issue"),
                {"request_id": fard_request.id},
            )
            register_mock.assert_not_called()

        self.assertFalse(
            models.Fard.objects.filter(request=fard_request).exists()
        )

    def test_fard_issuance_rejects_inactive_official_record(self):
        officer = self.create_government_user("Fard Officer")
        fard_request = self.create_fard_request(status="approved")

        record = self.land.official_record
        record.status = "disputed"
        record.save(update_fields=["status"])

        with patch("app.views.register_fard") as register_mock:
            self.client.force_login(officer)
            self.client.post(
                reverse("government-fard-issue"),
                {"request_id": fard_request.id},
            )
            register_mock.assert_not_called()

        self.assertFalse(
            models.Fard.objects.filter(request=fard_request).exists()
        )

    def test_fard_issuance_rejects_parcel_without_matching_verified_owner(self):
        officer = self.create_government_user("Fard Officer")
        fard_request = self.create_fard_request(status="approved")
        self.create_government_parcel()

        with patch("app.views.register_fard") as register_mock:
            self.client.force_login(officer)
            self.client.post(
                reverse("government-fard-issue"),
                {"request_id": fard_request.id},
            )
            register_mock.assert_not_called()

        self.assertFalse(
            models.Fard.objects.filter(request=fard_request).exists()
        )

    def test_fard_issuance_accepts_current_verified_parcel_owner(self):
        officer = self.create_government_user("Fard Officer")
        fard_request = self.create_fard_request(status="approved")
        parcel = self.create_government_parcel()

        models.GovernmentParcelOwnership.objects.create(
            parcel=parcel,
            user=self.citizen,
            owner_name="Test Citizen",
            owner_cnic=self.citizen.cnic,
            ownership_type="individual",
            is_current=True,
            government_verified=True,
        )

        with tempfile.TemporaryDirectory() as media_root:
            with self.settings(MEDIA_ROOT=media_root):
                with patch(
                    "app.views.generate_fard_pdf",
                    return_value=BytesIO(b"%PDF-test-document"),
                ), patch(
                    "app.views.calculate_document_hash_hex",
                    return_value="a" * 64,
                ), patch(
                    "app.views.register_fard",
                    return_value={
                        "status": 1,
                        "transactionHash": "0x" + "b" * 64,
                    },
                ) as register_mock:
                    self.client.force_login(officer)
                    self.client.post(
                        reverse("government-fard-issue"),
                        {"request_id": fard_request.id},
                    )

                    register_mock.assert_called_once()

        fard_request.refresh_from_db()
        self.assertEqual(fard_request.status, "issued")
        self.assertTrue(
            models.Fard.objects.filter(
                request=fard_request,
                is_verified=True,
            ).exists()
        )

    def test_fard_issuance_rejects_unverified_parcel(self):
        officer = self.create_government_user("Fard Officer")
        fard_request = self.create_fard_request(status="approved")
        self.create_government_parcel(verified=False)

        with patch("app.views.register_fard") as register_mock:
            self.client.force_login(officer)
            self.client.post(
                reverse("government-fard-issue"),
                {"request_id": fard_request.id},
            )
            register_mock.assert_not_called()

        self.assertFalse(
            models.Fard.objects.filter(request=fard_request).exists()
        )

    def test_fard_officer_can_issue_approved_fard(self):
        officer = self.create_government_user("Fard Officer")
        fard_request = self.create_fard_request(status="approved")

        with tempfile.TemporaryDirectory() as media_root:
            with self.settings(MEDIA_ROOT=media_root):
                with patch(
                    "app.views.generate_fard_pdf",
                    return_value=BytesIO(b"%PDF-test-document"),
                ), patch(
                    "app.views.calculate_document_hash_hex",
                    return_value="a" * 64,
                ) as hash_mock, patch(
                    "app.views.register_fard",
                    return_value={
                        "status": 1,
                        "transactionHash": "0x" + "b" * 64,
                    },
                ) as register_mock:

                    self.client.force_login(officer)

                    response = self.client.post(
                        reverse("government-fard-issue"),
                        {"request_id": fard_request.id},
                    )

                    self.assertEqual(response.status_code, 302)
                    register_mock.assert_called_once()
                    hash_mock.assert_called_once()

                    fard_request.refresh_from_db()

                    self.assertEqual(fard_request.status, "issued")

                    fard = models.Fard.objects.get(
                        request=fard_request
                    )

                    self.assertTrue(fard.is_verified)
                    self.assertTrue(fard.document)
                    self.assertEqual(
                        fard.blockchain_tx_hash,
                        "0x" + "b" * 64,
                    )

                    self.assertTrue(
                        models.FardAuditLog.objects.filter(
                            fard=fard,
                            action="issued",
                            performed_by=officer,
                        ).exists()
                    )

    def test_fard_issuance_blockchain_failure_does_not_issue_fard(self):
        officer = self.create_government_user("Fard Officer")
        fard_request = self.create_fard_request(status="approved")

        with tempfile.TemporaryDirectory() as media_root:
            with self.settings(MEDIA_ROOT=media_root):
                with patch(
                    "app.views.generate_fard_pdf",
                    return_value=BytesIO(b"%PDF-test-document"),
                ), patch(
                    "app.views.calculate_document_hash_hex",
                    return_value="a" * 64,
                ), patch(
                    "app.views.register_fard",
                    return_value={"status": 0},
                ):

                    self.client.force_login(officer)

                    self.client.post(
                        reverse("government-fard-issue"),
                        {"request_id": fard_request.id},
                    )

                    fard_request.refresh_from_db()

                    self.assertEqual(fard_request.status, "approved")
                    self.assertFalse(
                        models.Fard.objects.filter(
                            request=fard_request
                        ).exists()
                    )

    def test_fard_officer_cannot_issue_unapproved_request(self):
        officer = self.create_government_user("Fard Officer")
        fard_request = self.create_fard_request(status="pending")

        with patch("app.views.register_fard") as register_mock:
            self.client.force_login(officer)

            self.client.post(
                reverse("government-fard-issue"),
                {"request_id": fard_request.id},
            )

            register_mock.assert_not_called()

        self.assertFalse(
            models.Fard.objects.filter(
                request=fard_request
            ).exists()
        )

    def test_fard_issuance_without_transaction_hash_does_not_issue_fard(self):
        officer = self.create_government_user("Fard Officer")
        fard_request = self.create_fard_request(status="approved")

        with tempfile.TemporaryDirectory() as media_root:
            with self.settings(MEDIA_ROOT=media_root):
                with patch(
                    "app.views.generate_fard_pdf",
                    return_value=BytesIO(b"%PDF-test-document"),
                ), patch(
                    "app.views.calculate_document_hash_hex",
                    return_value="a" * 64,
                ), patch(
                    "app.views.register_fard",
                    return_value={"status": 1},
                ):
                    self.client.force_login(officer)

                    self.client.post(
                        reverse("government-fard-issue"),
                        {"request_id": fard_request.id},
                    )

        fard_request.refresh_from_db()
        self.assertEqual(fard_request.status, "approved")
        self.assertFalse(
            models.Fard.objects.filter(request=fard_request).exists()
        )

    # -----------------------------------------------------
    # PUBLIC VERIFICATION TESTS
    # -----------------------------------------------------

    def test_public_verification_accepts_matching_blockchain_and_document(self):
        fard = self.create_issued_fard()

        with tempfile.TemporaryDirectory() as media_root:
            with self.settings(MEDIA_ROOT=media_root):
                fard.document.save(
                    "verification-test.pdf",
                    ContentFile(b"%PDF-verification-test"),
                    save=True,
                )

                with patch(
                    "app.views.verify_fard_on_blockchain",
                    return_value={
                        "exists": True,
                        "revoked": False,
                        "landId": fard.land.id,
                        "documentHash": "0x" + "c" * 64,
                    },
                ), patch(
                    "app.views.calculate_document_hash_hex",
                    return_value="c" * 64,
                ):

                    response = self.client.get(
                        reverse("verify-fard"),
                        {"fard_no": fard.fard_no},
                    )

                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(
                        response.context["verification_status"],
                        "valid",
                    )

        self.assertFalse(
            models.FardAuditLog.objects.filter(
                fard=fard,
                action="verified",
            ).exists()
        )

    def test_unissued_fard_is_not_valid(self):
        fard_request = self.create_fard_request(status="approved")
        fard = self.create_issued_fard(request=fard_request)
        fard.is_verified = False
        fard.save(update_fields=["is_verified"])

        response = self.client.get(
            reverse("verify-fard"),
            {"fard_no": fard.fard_no},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.context["verification_status"],
            "invalid",
        )

    def test_public_verification_detects_tampered_document(self):
        fard = self.create_issued_fard()

        with tempfile.TemporaryDirectory() as media_root:
            with self.settings(MEDIA_ROOT=media_root):
                fard.document.save(
                    "tampered-test.pdf",
                    ContentFile(b"%PDF-original-document"),
                    save=True,
                )

                with patch(
                    "app.views.verify_fard_on_blockchain",
                    return_value={
                        "exists": True,
                        "revoked": False,
                        "landId": fard.land.id,
                        "documentHash": "d" * 64,
                    },
                ), patch(
                    "app.views.calculate_document_hash_hex",
                    return_value="c" * 64,
                ):
                    response = self.client.get(
                        reverse("verify-fard"),
                        {"fard_no": fard.fard_no},
                    )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.context["verification_status"],
            "document_tampered",
        )

    def test_public_verification_rejects_missing_blockchain_record(self):
        fard = self.create_issued_fard()

        with patch(
            "app.views.verify_fard_on_blockchain",
            return_value={"exists": False},
        ):
            response = self.client.get(
                reverse("verify-fard"),
                {"fard_no": fard.fard_no},
            )

        self.assertEqual(
            response.context["verification_status"],
            "blockchain_not_found",
        )

    def test_public_verification_detects_local_revocation_without_blockchain_call(self):
        fard = self.create_issued_fard()
        fard.is_revoked = True
        fard.save(update_fields=["is_revoked"])

        with patch(
            "app.views.verify_fard_on_blockchain"
        ) as blockchain_mock:
            response = self.client.get(
                reverse("verify-fard"),
                {"fard_no": fard.fard_no},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.context["verification_status"],
            "revoked",
        )
        blockchain_mock.assert_not_called()

    def test_public_verification_detects_expired_fard_without_blockchain_call(self):
        fard = self.create_issued_fard()
        fard.valid_until = timezone.now() - timedelta(seconds=1)
        fard.save(update_fields=["valid_until"])

        with patch(
            "app.views.verify_fard_on_blockchain"
        ) as blockchain_mock:
            response = self.client.get(
                reverse("verify-fard"),
                {"fard_no": fard.fard_no},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.context["verification_status"],
            "expired",
        )
        blockchain_mock.assert_not_called()

    def test_public_verification_accepts_fard_with_future_expiry(self):
        fard = self.create_issued_fard()
        fard.valid_until = timezone.now() + timedelta(days=30)
        fard.save(update_fields=["valid_until"])

        with tempfile.TemporaryDirectory() as media_root:
            with self.settings(MEDIA_ROOT=media_root):
                fard.document.save(
                    "future-expiry-test.pdf",
                    ContentFile(b"%PDF-future-expiry-test"),
                    save=True,
                )

                with patch(
                    "app.views.verify_fard_on_blockchain",
                    return_value={
                        "exists": True,
                        "revoked": False,
                        "landId": fard.land.id,
                        "documentHash": "0x" + "e" * 64,
                    },
                ), patch(
                    "app.views.calculate_document_hash_hex",
                    return_value="e" * 64,
                ):
                    response = self.client.get(
                        reverse("verify-fard"),
                        {"fard_no": fard.fard_no},
                    )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.context["verification_status"],
            "valid",
        )

    def test_public_verification_detects_blockchain_revocation(self):
        fard = self.create_issued_fard()

        with patch(
            "app.views.verify_fard_on_blockchain",
            return_value={
                "exists": True,
                "revoked": True,
                "landId": fard.land.id,
                "documentHash": "c" * 64,
            },
        ):
            response = self.client.get(
                reverse("verify-fard"),
                {"fard_no": fard.fard_no},
            )

        self.assertEqual(
            response.context["verification_status"],
            "revoked",
        )

    def test_public_verification_detects_blockchain_land_mismatch(self):
        fard = self.create_issued_fard()

        with patch(
            "app.views.verify_fard_on_blockchain",
            return_value={
                "exists": True,
                "revoked": False,
                "landId": fard.land.id + 100,
                "documentHash": "c" * 64,
            },
        ):
            response = self.client.get(
                reverse("verify-fard"),
                {"fard_no": fard.fard_no},
            )

        self.assertEqual(
            response.context["verification_status"],
            "land_mismatch",
        )

    # -----------------------------------------------------
    # REVOCATION TESTS
    # -----------------------------------------------------

    def test_fard_officer_can_revoke_fard_after_blockchain_success(self):
        officer = self.create_government_user("Fard Officer")
        fard = self.create_issued_fard()

        with patch(
            "app.views.revoke_fard",
            return_value={
                "status": 1,
                "transactionHash": "0x" + "d" * 64,
            },
        ) as revoke_mock:

            self.client.force_login(officer)

            response = self.client.post(
                reverse("government-fard-revoke"),
                {
                    "fard_id": fard.id,
                    "revocation_reason": "Official record correction",
                },
            )

            self.assertEqual(response.status_code, 302)
            revoke_mock.assert_called_once_with(fard.fard_no)

        fard.refresh_from_db()

        self.assertTrue(fard.is_revoked)
        self.assertEqual(fard.revoked_by, officer)
        self.assertEqual(
            fard.revocation_reason,
            "Official record correction",
        )
        self.assertEqual(
            fard.revocation_tx_hash,
            "0x" + "d" * 64,
        )

        self.assertTrue(
            models.FardAuditLog.objects.filter(
                fard=fard,
                action="revoked",
                performed_by=officer,
            ).exists()
        )

    def test_blockchain_revocation_failure_does_not_change_local_fard(self):
        officer = self.create_government_user("Fard Officer")
        fard = self.create_issued_fard()

        with patch(
            "app.views.revoke_fard",
            return_value={"status": 0},
        ):
            self.client.force_login(officer)

            self.client.post(
                reverse("government-fard-revoke"),
                {
                    "fard_id": fard.id,
                    "revocation_reason": "Test revocation",
                },
            )

        fard.refresh_from_db()

        self.assertFalse(fard.is_revoked)
        self.assertEqual(fard.revocation_tx_hash, "")

        self.assertFalse(
            models.FardAuditLog.objects.filter(
                fard=fard,
                action="revoked",
            ).exists()
        )

    def test_fard_officer_cannot_revoke_fard_outside_assigned_area(self):
        officer = self.create_government_user(
            "Fard Officer",
            area=self.other_district,
        )
        fard = self.create_issued_fard()

        with patch("app.views.revoke_fard") as revoke_mock:
            self.client.force_login(officer)

            response = self.client.post(
                reverse("government-fard-revoke"),
                {
                    "fard_id": fard.id,
                    "revocation_reason": "Test",
                },
            )

            self.assertEqual(response.status_code, 403)
            revoke_mock.assert_not_called()

        fard.refresh_from_db()
        self.assertFalse(fard.is_revoked)

    def test_revocation_without_transaction_hash_does_not_change_local_fard(self):
        officer = self.create_government_user("Fard Officer")
        fard = self.create_issued_fard()

        with patch(
            "app.views.revoke_fard",
            return_value={"status": 1},
        ) as revoke_mock:
            self.client.force_login(officer)

            self.client.post(
                reverse("government-fard-revoke"),
                {
                    "fard_id": fard.id,
                    "revocation_reason": "Test missing transaction hash",
                },
            )

        revoke_mock.assert_called_once_with(fard.fard_no)

        fard.refresh_from_db()
        self.assertFalse(fard.is_revoked)
        self.assertEqual(fard.revocation_tx_hash, "")
        self.assertFalse(
            models.FardAuditLog.objects.filter(
                fard=fard,
                action="revoked",
            ).exists()
        )

    def test_fard_cannot_be_revoked_without_reason(self):
        officer = self.create_government_user("Fard Officer")
        fard = self.create_issued_fard()

        with patch("app.views.revoke_fard") as revoke_mock:
            self.client.force_login(officer)

            self.client.post(
                reverse("government-fard-revoke"),
                {
                    "fard_id": fard.id,
                    "revocation_reason": "   ",
                },
            )

            revoke_mock.assert_not_called()

        fard.refresh_from_db()
        self.assertFalse(fard.is_revoked)

    def test_already_revoked_fard_cannot_be_revoked_again(self):
        officer = self.create_government_user("Fard Officer")
        fard = self.create_issued_fard()
        fard.is_revoked = True
        fard.revocation_reason = "Previously revoked"
        fard.save(update_fields=["is_revoked", "revocation_reason"])

        with patch("app.views.revoke_fard") as revoke_mock:
            self.client.force_login(officer)

            self.client.post(
                reverse("government-fard-revoke"),
                {
                    "fard_id": fard.id,
                    "revocation_reason": "Second revocation attempt",
                },
            )

            revoke_mock.assert_not_called()

        fard.refresh_from_db()
        self.assertTrue(fard.is_revoked)
        self.assertEqual(fard.revocation_reason, "Previously revoked")

    # -----------------------------------------------------
    def test_revocation_receipt_timeout_recovers_confirmed_blockchain_transaction(self):
        officer = self.create_government_user("Fard Officer")
        fard = self.create_issued_fard()
        recovered_hash = "0x" + "e" * 64

        with patch(
            "app.views.revoke_fard",
            side_effect=TimeoutError("Receipt wait timed out"),
        ), patch(
            "app.views.recover_fard_revocation",
            return_value={
                "exists": True,
                "revoked": True,
                "transactionHash": recovered_hash,
                "blockNumber": 123,
                "issuer": "0x" + "1" * 40,
                "revokedAt": 123456789,
            },
        ) as recovery_mock:
            self.client.force_login(officer)

            response = self.client.post(
                reverse("government-fard-revoke"),
                {
                    "fard_id": fard.id,
                    "revocation_reason": "Recovered after receipt timeout",
                },
            )

        self.assertEqual(response.status_code, 302)
        recovery_mock.assert_called_once_with(fard.fard_no)

        fard.refresh_from_db()
        self.assertTrue(fard.is_revoked)
        self.assertEqual(fard.revocation_tx_hash, recovered_hash)
        self.assertEqual(fard.revoked_by, officer)

        audit = models.FardAuditLog.objects.get(
            fard=fard,
            action="revoked",
        )
        self.assertEqual(audit.blockchain_tx_hash, recovered_hash)
        self.assertEqual(
            audit.reason,
            "Recovered after receipt timeout",
        )

    def test_revocation_receipt_timeout_without_chain_confirmation_keeps_local_fard_unchanged(self):
        officer = self.create_government_user("Fard Officer")
        fard = self.create_issued_fard()

        with patch(
            "app.views.revoke_fard",
            side_effect=TimeoutError("Receipt wait timed out"),
        ), patch(
            "app.views.recover_fard_revocation",
            return_value={
                "exists": True,
                "revoked": False,
                "transactionHash": "",
                "blockNumber": None,
                "issuer": "",
                "revokedAt": None,
            },
        ) as recovery_mock:
            self.client.force_login(officer)

            response = self.client.post(
                reverse("government-fard-revoke"),
                {
                    "fard_id": fard.id,
                    "revocation_reason": "Unconfirmed revocation",
                },
            )

        self.assertEqual(response.status_code, 302)
        recovery_mock.assert_called_once_with(fard.fard_no)

        fard.refresh_from_db()
        self.assertFalse(fard.is_revoked)
        self.assertEqual(fard.revocation_tx_hash, "")

        self.assertFalse(
            models.FardAuditLog.objects.filter(
                fard=fard,
                action="revoked",
            ).exists()
        )

    # JURISDICTION AND AUDIT TESTS
    # -----------------------------------------------------

    def test_government_fard_detail_is_scoped_to_assigned_area(self):
        officer = self.create_government_user(
            "Government Officer",
            area=self.other_district,
        )
        fard = self.create_issued_fard()

        self.client.force_login(officer)

        response = self.client.get(
            reverse(
                "government-fard-detail",
                kwargs={"pk": fard.pk},
            )
        )

        self.assertEqual(response.status_code, 404)

    def test_fard_audit_log_cannot_be_updated(self):
        fard = self.create_issued_fard()

        audit = models.FardAuditLog.objects.create(
            fard=fard,
            action="issued",
            reason="Original reason",
        )

        audit.reason = "Changed reason"

        with self.assertRaises(ValueError):
            audit.save()

        audit.refresh_from_db()
        self.assertEqual(audit.reason, "Original reason")

    def test_fard_audit_log_cannot_be_deleted(self):
        fard = self.create_issued_fard()

        audit = models.FardAuditLog.objects.create(
            fard=fard,
            action="issued",
            reason="Original reason",
        )

        with self.assertRaises(ValueError):
            audit.delete()

        self.assertTrue(
            models.FardAuditLog.objects.filter(
                pk=audit.pk
            ).exists()
        )
