from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from unittest.mock import patch

from app import models


class LandMapCorrectionModelTests(TestCase):

    def setUp(self):
        self.owner = models.User.objects.create_user(
            username="map_correction_owner",
            password="TestPass123!",
            email="map-owner@example.com",
            cnic="3520298765431",
            wallet="map-correction-owner-wallet",
        )

        self.land = models.Land.objects.create(
            user=self.owner,
            area=5,
            address="Test property for map correction",
            price=100000,
            survey_no="MAP-CORR-001",
            document=SimpleUploadedFile(
                "map-correction-test.txt",
                b"Test document",
                content_type="text/plain",
            ),
            latitude="33.6844000",
            longitude="73.0479000",
            boundary_geojson={
                "type": "Polygon",
                "coordinates": [[
                    [73.0470, 33.6840],
                    [73.0480, 33.6840],
                    [73.0480, 33.6850],
                    [73.0470, 33.6840],
                ]],
            },
        )

        self.original_geometry = {
            "latitude": "33.6844000",
            "longitude": "73.0479000",
            "boundary_geojson": {
                "type": "Polygon",
                "coordinates": [[
                    [73.0470, 33.6840],
                    [73.0480, 33.6840],
                    [73.0480, 33.6850],
                    [73.0470, 33.6840],
                ]],
            },
        }

        self.proposed_geometry = {
            "latitude": "33.6850000",
            "longitude": "73.0485000",
            "boundary_geojson": {
                "type": "Polygon",
                "coordinates": [[
                    [73.0480, 33.6845],
                    [73.0490, 33.6845],
                    [73.0490, 33.6855],
                    [73.0480, 33.6845],
                ]],
            },
        }

    def create_correction_request(self, **overrides):
        data = {
            "land": self.land,
            "submitted_by": self.owner,
            "original_geometry": self.original_geometry,
            "proposed_geometry": self.proposed_geometry,
            "reason": "The originally registered map location needs correction.",
        }
        data.update(overrides)

        return models.LandMapCorrectionRequest.objects.create(**data)

    def test_correction_request_preserves_geometry_snapshots(self):
        request = self.create_correction_request()

        self.assertEqual(request.land, self.land)
        self.assertEqual(request.submitted_by, self.owner)
        self.assertEqual(request.original_geometry, self.original_geometry)
        self.assertEqual(request.proposed_geometry, self.proposed_geometry)
        self.assertEqual(request.status, "pending_patwari")
        self.assertTrue(request.reason)
        self.assertIsNotNone(request.created_at)
        self.assertIsNotNone(request.updated_at)

    def test_only_one_active_correction_request_per_land(self):
        self.create_correction_request()

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                self.create_correction_request()

    def test_new_request_allowed_after_previous_request_is_approved(self):
        first = self.create_correction_request()
        first.status = "approved"
        first.save(update_fields=["status", "updated_at"])

        second = self.create_correction_request()

        self.assertNotEqual(first.pk, second.pk)
        self.assertEqual(first.status, "approved")
        self.assertEqual(second.status, "pending_patwari")

    def test_new_request_allowed_after_previous_request_is_rejected(self):
        first = self.create_correction_request()
        first.status = "rejected"
        first.save(update_fields=["status", "updated_at"])

        second = self.create_correction_request()

        self.assertNotEqual(first.pk, second.pk)
        self.assertEqual(first.status, "rejected")
        self.assertEqual(second.status, "pending_patwari")

    def test_audit_log_preserves_both_geometry_snapshots(self):
        audit = models.LandMapAuditLog.objects.create(
            land=self.land,
            action="direct_edit",
            performed_by=self.owner,
            previous_geometry=self.original_geometry,
            new_geometry=self.proposed_geometry,
            reason="Citizen corrected the property map before government submission.",
        )

        self.assertEqual(audit.land, self.land)
        self.assertEqual(audit.performed_by, self.owner)
        self.assertEqual(audit.previous_geometry, self.original_geometry)
        self.assertEqual(audit.new_geometry, self.proposed_geometry)
        self.assertEqual(audit.action, "direct_edit")
        self.assertIsNotNone(audit.created_at)
        self.assertIsNotNone(audit.updated_at)

    def test_audit_log_cannot_be_updated_or_deleted(self):
        audit = models.LandMapAuditLog.objects.create(
            land=self.land,
            action="direct_edit",
            performed_by=self.owner,
            previous_geometry=self.original_geometry,
            new_geometry=self.proposed_geometry,
            reason="Immutability test.",
        )

        audit.reason = "Attempted modification."

        with self.assertRaisesMessage(
            ValueError,
            "LandMapAuditLog entries are immutable.",
        ):
            audit.save()

        with self.assertRaisesMessage(
            ValueError,
            "LandMapAuditLog entries cannot be deleted.",
        ):
            audit.delete()

        audit.refresh_from_db()
        self.assertEqual(audit.reason, "Immutability test.")

    def test_audit_log_created_timestamp_is_populated(self):
        audit = models.LandMapAuditLog.objects.create(
            land=self.land,
            action="correction_approved",
            performed_by=self.owner,
            previous_geometry=self.original_geometry,
            new_geometry=self.proposed_geometry,
            reason="Timestamp verification.",
        )

        self.assertIsNotNone(audit.created_at)
        self.assertIsNotNone(audit.updated_at)
        self.assertLessEqual(audit.created_at, timezone.now())


class LandMapCorrectionSubmissionViewTests(TestCase):

    def setUp(self):
        self.owner = models.User.objects.create_user(
            username="map_view_owner",
            password="TestPass123!",
            email="map-view-owner@example.com",
            cnic="3520298765432",
            wallet="map-view-owner-wallet",
        )

        self.other_user = models.User.objects.create_user(
            username="map_view_other",
            password="TestPass123!",
            email="map-view-other@example.com",
            cnic="3520298765433",
            wallet="map-view-other-wallet",
        )

        self.area = models.AdministrativeArea.objects.create(
            name="Map Correction Test District",
            area_type="district",
            code="MAP-CORR-VIEW-DISTRICT",
            is_active=True,
        )

        self.land = models.Land.objects.create(
            user=self.owner,
            area=5,
            address="Map correction view test property",
            price=100000,
            survey_no="MAP-CORR-VIEW-001",
            document=SimpleUploadedFile(
                "map-view-test.txt",
                b"Test document",
                content_type="text/plain",
            ),
            latitude="33.6844000",
            longitude="73.0479000",
            boundary_geojson={
                "type": "Polygon",
                "coordinates": [[
                    [73.0470, 33.6840],
                    [73.0480, 33.6840],
                    [73.0480, 33.6850],
                    [73.0470, 33.6840],
                ]],
            },
        )

        models.OfficialLandRecord.objects.create(
            land=self.land,
            administrative_area=self.area,
            official_record_no="MAP-CORR-VIEW-OLR-001",
        )

        self.url = reverse(
            "citizen-land-map-correction",
            args=[self.land.pk],
        )

        self.valid_post = {
            "latitude": "33.6845000",
            "longitude": "73.0475000",
            "boundary_geojson": "",
            "reason": "The registered boundary needs correction.",
        }

    def test_owner_can_open_correction_editor(self):
        self.client.force_login(self.owner)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(
            response,
            "user/land-map-correction.html",
        )
        self.assertContains(response, "Request Property Map Correction")

    def test_non_owner_cannot_open_or_submit_correction(self):
        self.client.force_login(self.other_user)

        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 404)

        response = self.client.post(self.url, self.valid_post)
        self.assertEqual(response.status_code, 404)

        self.assertFalse(
            models.LandMapCorrectionRequest.objects.filter(
                land=self.land
            ).exists()
        )

    def test_owner_can_submit_valid_pin_only_correction(self):
        self.client.force_login(self.owner)

        response = self.client.post(self.url, self.valid_post)

        self.assertRedirects(response, reverse("my-land"))

        correction = models.LandMapCorrectionRequest.objects.get(
            land=self.land
        )

        self.assertEqual(correction.submitted_by, self.owner)
        self.assertEqual(correction.administrative_area, self.area)
        self.assertEqual(correction.status, "pending_patwari")
        self.assertEqual(
            correction.original_geometry["latitude"],
            "33.6844000",
        )
        self.assertEqual(
            correction.proposed_geometry["latitude"],
            "33.6845000",
        )
        self.assertIsNone(
            correction.proposed_geometry["boundary_geojson"]
        )

        # Submission must not modify the existing property map.
        self.land.refresh_from_db()
        self.assertEqual(str(self.land.latitude), "33.6844000")
        self.assertIsNotNone(self.land.boundary_geojson)

    def test_submission_rejects_geometry_changed_before_lock(self):
        self.client.force_login(self.owner)

        original_select_for_update = (
            models.Land.objects.select_for_update
        )

        def change_geometry_before_lock(*args, **kwargs):
            models.Land.objects.filter(pk=self.land.pk).update(
                latitude="33.6846000"
            )
            return original_select_for_update(*args, **kwargs)

        with patch.object(
            models.Land.objects,
            "select_for_update",
            side_effect=change_geometry_before_lock,
        ):
            response = self.client.post(self.url, self.valid_post)

        self.assertEqual(response.status_code, 409)
        self.assertContains(
            response,
            "map changed while you were submitting",
            status_code=409,
        )
        self.assertFalse(
            models.LandMapCorrectionRequest.objects.filter(
                land=self.land
            ).exists()
        )

        self.land.refresh_from_db()
        self.assertEqual(str(self.land.latitude), "33.6846000")

    def test_submission_rejects_empty_geometry(self):
        self.client.force_login(self.owner)

        response = self.client.post(
            self.url,
            {
                "latitude": "",
                "longitude": "",
                "boundary_geojson": "",
                "reason": "Remove all map geometry.",
            },
        )

        self.assertEqual(response.status_code, 400)
        self.assertContains(
            response,
            "A property map must contain",
            status_code=400,
        )
        self.assertFalse(
            models.LandMapCorrectionRequest.objects.filter(
                land=self.land
            ).exists()
        )

    def test_submission_rejects_pin_outside_boundary(self):
        self.client.force_login(self.owner)

        response = self.client.post(
            self.url,
            {
                "latitude": "34.0000000",
                "longitude": "74.0000000",
                "boundary_geojson": (
                    '{"type":"Polygon","coordinates":'
                    '[[[73.047,33.684],[73.048,33.684],'
                    '[73.048,33.685],[73.047,33.684]]]}'
                ),
                "reason": "Correct the map location.",
            },
        )

        self.assertEqual(response.status_code, 400)
        self.assertContains(
            response,
            "inside or on the property boundary",
            status_code=400,
        )

    def test_submission_requires_reason(self):
        self.client.force_login(self.owner)

        data = dict(self.valid_post)
        data["reason"] = ""

        response = self.client.post(self.url, data)

        self.assertEqual(response.status_code, 400)
        self.assertFalse(
            models.LandMapCorrectionRequest.objects.filter(
                land=self.land
            ).exists()
        )

    def test_submission_rejected_without_official_record(self):
        self.land.official_record.delete()
        self.client.force_login(self.owner)

        response = self.client.get(self.url)

        self.assertRedirects(response, reverse("my-land"))
        self.assertFalse(
            models.LandMapCorrectionRequest.objects.filter(
                land=self.land
            ).exists()
        )

    def test_submission_rejected_without_official_jurisdiction(self):
        record = self.land.official_record
        record.administrative_area = None
        record.save(update_fields=["administrative_area"])

        self.client.force_login(self.owner)

        response = self.client.get(self.url)

        self.assertRedirects(response, reverse("my-land"))
        self.assertFalse(
            models.LandMapCorrectionRequest.objects.filter(
                land=self.land
            ).exists()
        )

    def test_submission_rejected_for_inactive_jurisdiction(self):
        self.area.is_active = False
        self.area.save(update_fields=["is_active"])

        self.client.force_login(self.owner)

        response = self.client.get(self.url)

        self.assertRedirects(response, reverse("my-land"))
        self.assertFalse(
            models.LandMapCorrectionRequest.objects.filter(
                land=self.land
            ).exists()
        )

    def test_duplicate_active_request_is_not_created(self):
        models.LandMapCorrectionRequest.objects.create(
            land=self.land,
            submitted_by=self.owner,
            original_geometry={
                "latitude": "33.6844000",
                "longitude": "73.0479000",
                "boundary_geojson": self.land.boundary_geojson,
            },
            proposed_geometry={
                "latitude": "33.6845000",
                "longitude": "73.0475000",
                "boundary_geojson": None,
            },
            reason="Existing active request.",
            administrative_area=self.area,
            status="pending_patwari",
        )

        self.client.force_login(self.owner)

        response = self.client.post(self.url, self.valid_post)

        self.assertRedirects(response, reverse("my-land"))
        self.assertEqual(
            models.LandMapCorrectionRequest.objects.filter(
                land=self.land,
                status__in=("pending_patwari", "pending_registrar"),
            ).count(),
            1,
        )


class LandMapCorrectionGovernmentReviewTests(TestCase):

    def setUp(self):
        self.owner = models.User.objects.create_user(
            username="map_review_owner",
            password="TestPass123!",
            email="map-review-owner@example.com",
            cnic="3520298765441",
            wallet="map-review-owner-wallet",
        )

        self.area = models.AdministrativeArea.objects.create(
            name="Map Review Test District",
            area_type="district",
            code="MAP-REVIEW-DISTRICT",
            is_active=True,
        )

        self.land = self.create_land(
            self.area,
            "MAP-REVIEW-001",
            "Map review test property",
        )

        self.original_geometry = {
            "latitude": "33.6844000",
            "longitude": "73.0479000",
            "boundary_geojson": self.land.boundary_geojson,
        }

        self.proposed_geometry = {
            "latitude": "33.6850000",
            "longitude": "73.0485000",
            "boundary_geojson": {
                "type": "Polygon",
                "coordinates": [[
                    [73.0480, 33.6845],
                    [73.0490, 33.6845],
                    [73.0490, 33.6855],
                    [73.0480, 33.6855],
                    [73.0480, 33.6845],
                ]],
            },
        }

        self.queue_url = reverse(
            "government-land-map-correction-list"
        )

    def create_land(self, area, survey_no, address):
        land = models.Land.objects.create(
            user=self.owner,
            area=5,
            address=address,
            price=100000,
            survey_no=survey_no,
            document=SimpleUploadedFile(
                survey_no.lower() + ".txt",
                b"Test document",
                content_type="text/plain",
            ),
            latitude="33.6844000",
            longitude="73.0479000",
            boundary_geojson={
                "type": "Polygon",
                "coordinates": [[
                    [73.0470, 33.6840],
                    [73.0480, 33.6840],
                    [73.0480, 33.6850],
                    [73.0470, 33.6850],
                    [73.0470, 33.6840],
                ]],
            },
        )

        models.OfficialLandRecord.objects.create(
            land=land,
            administrative_area=area,
            official_record_no="OLR-" + survey_no,
        )
        return land

    def create_officer(self, role, username):
        officer = models.User.objects.create_user(
            username=username,
            password="TestPass123!",
            email=username + "@example.com",
            cnic="35202987654" + str(
                models.User.objects.count() % 10
            ),
            wallet=username + "-wallet",
        )

        group, _ = Group.objects.get_or_create(name=role)
        officer.groups.add(group)

        models.GovernmentStaffAssignment.objects.create(
            user=officer,
            administrative_area=self.area,
            role=role,
            is_active=True,
        )
        return officer

    def create_correction(self, land=None, area=None, status="pending_patwari"):
        land = land or self.land
        area = area or self.area

        original = {
            "latitude": str(land.latitude),
            "longitude": str(land.longitude),
            "boundary_geojson": land.boundary_geojson,
        }

        return models.LandMapCorrectionRequest.objects.create(
            land=land,
            submitted_by=self.owner,
            original_geometry=original,
            proposed_geometry=self.proposed_geometry,
            reason="The existing property map needs correction.",
            administrative_area=area,
            status=status,
        )

    def detail_url(self, correction):
        return reverse(
            "government-land-map-correction-detail",
            args=[correction.pk],
        )

    def forward_to_registrar(self, correction, patwari):
        self.client.force_login(patwari)
        return self.client.post(
            self.detail_url(correction),
            {
                "action": "recommend",
                "remarks": "Inspected the submitted map and recommend correction.",
            },
        )

    def test_patwari_queue_shows_only_assigned_area_patwari_cases(self):
        patwari = self.create_officer("Patwari", "map_review_patwari")
        local_case = self.create_correction()

        other_area = models.AdministrativeArea.objects.create(
            name="Other Map Review District",
            area_type="district",
            code="MAP-REVIEW-OTHER",
            is_active=True,
        )
        other_land = self.create_land(
            other_area,
            "MAP-REVIEW-OTHER-001",
            "Other district property",
        )
        other_case = self.create_correction(
            land=other_land,
            area=other_area,
        )

        self.client.force_login(patwari)
        response = self.client.get(self.queue_url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "MAP-REVIEW-001")
        self.assertNotContains(response, "MAP-REVIEW-OTHER-001")
        self.assertEqual(
            set(response.context["corrections"].values_list("pk", flat=True)),
            {local_case.pk},
        )
        self.assertNotIn(
            other_case.pk,
            response.context["corrections"].values_list("pk", flat=True),
        )

    def test_registrar_queue_shows_only_pending_registrar_cases(self):
        registrar = self.create_officer(
            "Land Registrar",
            "map_review_registrar_queue",
        )
        pending_patwari = self.create_correction()

        registrar_land = self.create_land(
            self.area,
            "MAP-REVIEW-REGISTRAR-001",
            "Registrar queue test property",
        )
        pending_registrar = self.create_correction(
            land=registrar_land,
            status="pending_registrar",
        )

        self.client.force_login(registrar)
        response = self.client.get(self.queue_url)

        self.assertEqual(response.status_code, 200)
        visible_ids = set(
            response.context["corrections"].values_list("pk", flat=True)
        )
        self.assertEqual(visible_ids, {pending_registrar.pk})
        self.assertNotIn(pending_patwari.pk, visible_ids)

    def test_patwari_can_open_and_forward_correction(self):
        patwari = self.create_officer("Patwari", "map_review_forwarder")
        correction = self.create_correction()

        self.client.force_login(patwari)

        get_response = self.client.get(self.detail_url(correction))
        self.assertEqual(get_response.status_code, 200)
        self.assertTrue(get_response.context["can_review"])

        response = self.client.post(
            self.detail_url(correction),
            {
                "action": "recommend",
                "remarks": "Field inspection completed. Map correction recommended.",
            },
        )

        self.assertRedirects(response, self.queue_url)

        correction.refresh_from_db()
        self.assertEqual(correction.status, "pending_registrar")
        self.assertEqual(correction.patwari_reviewer, patwari)
        self.assertEqual(
            correction.patwari_recommendation,
            "Field inspection completed. Map correction recommended.",
        )
        self.assertIsNotNone(correction.patwari_reviewed_at)

        self.land.refresh_from_db()
        self.assertEqual(str(self.land.latitude), "33.6844000")
        self.assertEqual(
            models.LandMapAuditLog.objects.filter(
                correction_request=correction
            ).count(),
            0,
        )

    def test_patwari_cannot_forward_without_recommendation(self):
        patwari = self.create_officer(
            "Patwari",
            "map_review_empty_recommendation",
        )
        correction = self.create_correction()

        self.client.force_login(patwari)
        response = self.client.post(
            self.detail_url(correction),
            {"action": "recommend", "remarks": ""},
        )

        self.assertRedirects(response, self.detail_url(correction))
        correction.refresh_from_db()
        self.assertEqual(correction.status, "pending_patwari")
        self.assertIsNone(correction.patwari_reviewed_at)

    def test_registrar_approval_updates_geometry_and_creates_audit(self):
        patwari = self.create_officer(
            "Patwari",
            "map_review_approval_patwari",
        )
        registrar = self.create_officer(
            "Land Registrar",
            "map_review_approval_registrar",
        )
        correction = self.create_correction()

        self.forward_to_registrar(correction, patwari)

        self.client.force_login(registrar)
        response = self.client.post(
            self.detail_url(correction),
            {
                "action": "approve",
                "remarks": "Verified and approved by Land Registrar.",
            },
        )

        self.assertRedirects(response, self.detail_url(correction))

        correction.refresh_from_db()
        self.land.refresh_from_db()

        self.assertEqual(correction.status, "approved")
        self.assertEqual(correction.registrar_reviewer, registrar)
        self.assertEqual(
            correction.registrar_decision_remarks,
            "Verified and approved by Land Registrar.",
        )
        self.assertIsNotNone(correction.registrar_decided_at)

        self.assertEqual(str(self.land.latitude), "33.6850000")
        self.assertEqual(str(self.land.longitude), "73.0485000")
        self.assertEqual(
            self.land.boundary_geojson,
            self.proposed_geometry["boundary_geojson"],
        )

        audit = models.LandMapAuditLog.objects.get(
            correction_request=correction
        )
        self.assertEqual(audit.action, "correction_approved")
        self.assertEqual(audit.performed_by, registrar)
        self.assertEqual(audit.previous_geometry, self.original_geometry)
        self.assertEqual(
            audit.new_geometry["latitude"],
            "33.6850000",
        )

    def test_registrar_rejection_does_not_change_property_geometry(self):
        patwari = self.create_officer(
            "Patwari",
            "map_review_rejection_patwari",
        )
        registrar = self.create_officer(
            "Land Registrar",
            "map_review_rejection_registrar",
        )
        correction = self.create_correction()

        self.forward_to_registrar(correction, patwari)

        self.client.force_login(registrar)
        response = self.client.post(
            self.detail_url(correction),
            {
                "action": "reject",
                "remarks": "Submitted boundary does not match the record.",
            },
        )

        self.assertRedirects(response, self.detail_url(correction))

        correction.refresh_from_db()
        self.land.refresh_from_db()

        self.assertEqual(correction.status, "rejected")
        self.assertEqual(str(self.land.latitude), "33.6844000")
        self.assertEqual(str(self.land.longitude), "73.0479000")
        self.assertEqual(
            self.land.boundary_geojson,
            self.original_geometry["boundary_geojson"],
        )
        self.assertFalse(
            models.LandMapAuditLog.objects.filter(
                correction_request=correction
            ).exists()
        )

    def test_registrar_cannot_decide_without_remarks(self):
        patwari = self.create_officer(
            "Patwari",
            "map_review_remarks_patwari",
        )
        registrar = self.create_officer(
            "Land Registrar",
            "map_review_remarks_registrar",
        )
        correction = self.create_correction()

        self.forward_to_registrar(correction, patwari)

        self.client.force_login(registrar)
        response = self.client.post(
            self.detail_url(correction),
            {"action": "approve", "remarks": ""},
        )

        self.assertRedirects(response, self.detail_url(correction))
        correction.refresh_from_db()
        self.assertEqual(correction.status, "pending_registrar")
        self.assertIsNone(correction.registrar_decided_at)

    def test_stale_property_geometry_blocks_approval(self):
        patwari = self.create_officer(
            "Patwari",
            "map_review_stale_patwari",
        )
        registrar = self.create_officer(
            "Land Registrar",
            "map_review_stale_registrar",
        )
        correction = self.create_correction()

        self.forward_to_registrar(correction, patwari)

        self.land.latitude = "33.6846000"
        self.land.save(update_fields=["latitude", "updated_at"])

        self.client.force_login(registrar)
        response = self.client.post(
            self.detail_url(correction),
            {
                "action": "approve",
                "remarks": "Attempt approval after property map changed.",
            },
        )

        self.assertRedirects(response, self.detail_url(correction))

        correction.refresh_from_db()
        self.land.refresh_from_db()

        self.assertEqual(correction.status, "pending_registrar")
        self.assertEqual(str(self.land.latitude), "33.6846000")
        self.assertFalse(
            models.LandMapAuditLog.objects.filter(
                correction_request=correction
            ).exists()
        )

    def test_invalid_proposed_geometry_blocks_approval(self):
        patwari = self.create_officer(
            "Patwari",
            "map_review_invalid_patwari",
        )
        registrar = self.create_officer(
            "Land Registrar",
            "map_review_invalid_registrar",
        )
        correction = self.create_correction()

        self.forward_to_registrar(correction, patwari)

        correction.proposed_geometry = {
            "latitude": "33.6850000",
            "longitude": "73.0485000",
            "boundary_geojson": {
                "type": "Point",
                "coordinates": [73.0485, 33.6850],
            },
        }
        correction.save(update_fields=["proposed_geometry", "updated_at"])

        self.client.force_login(registrar)
        response = self.client.post(
            self.detail_url(correction),
            {
                "action": "approve",
                "remarks": "Attempt approval of invalid geometry.",
            },
        )

        self.assertRedirects(response, self.detail_url(correction))

        correction.refresh_from_db()
        self.land.refresh_from_db()

        self.assertEqual(correction.status, "pending_registrar")
        self.assertEqual(str(self.land.latitude), "33.6844000")
        self.assertFalse(
            models.LandMapAuditLog.objects.filter(
                correction_request=correction
            ).exists()
        )

    def test_role_without_active_assignment_gets_empty_queue_and_no_detail(self):
        officer = models.User.objects.create_user(
            username="map_review_no_assignment",
            password="TestPass123!",
            email="map-review-no-assignment@example.com",
            cnic="3520298765451",
            wallet="map-review-no-assignment-wallet",
        )
        group, _ = Group.objects.get_or_create(name="Patwari")
        officer.groups.add(group)

        correction = self.create_correction()

        self.client.force_login(officer)
        response = self.client.get(self.queue_url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["corrections"].count(), 0)

        response = self.client.get(self.detail_url(correction))
        self.assertEqual(response.status_code, 404)

    def test_patwari_assignment_cannot_open_registrar_stage_detail(self):
        officer = self.create_officer(
            "Patwari",
            "map_review_dual_role_wrong_stage",
        )

        registrar_group, _ = Group.objects.get_or_create(
            name="Land Registrar"
        )
        officer.groups.add(registrar_group)

        correction = self.create_correction(
            status="pending_registrar"
        )

        self.client.force_login(officer)
        response = self.client.get(self.detail_url(correction))

        self.assertEqual(response.status_code, 404)

    def test_kanungo_cannot_access_map_correction_queue_or_detail(self):
        kanungo = self.create_officer("Kanungo", "map_review_kanungo")
        correction = self.create_correction()

        self.client.force_login(kanungo)

        self.assertEqual(
            self.client.get(self.queue_url).status_code,
            403,
        )
        self.assertEqual(
            self.client.get(self.detail_url(correction)).status_code,
            403,
        )

    def test_inactive_jurisdiction_hides_queue_and_detail(self):
        patwari = self.create_officer(
            "Patwari",
            "map_review_inactive_area",
        )
        correction = self.create_correction()

        self.area.is_active = False
        self.area.save(update_fields=["is_active"])

        self.client.force_login(patwari)

        response = self.client.get(self.queue_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["corrections"].count(), 0)

        self.assertEqual(
            self.client.get(self.detail_url(correction)).status_code,
            404,
        )

    def test_superuser_can_see_both_review_stages(self):
        admin = models.User.objects.create_superuser(
            username="map_review_superuser",
            password="TestPass123!",
            email="map-review-superuser@example.com",
            cnic="3520298765452",
            wallet="map-review-superuser-wallet",
        )

        patwari_case = self.create_correction()

        registrar_land = self.create_land(
            self.area,
            "MAP-REVIEW-SUPERUSER-001",
            "Superuser queue test property",
        )
        registrar_case = self.create_correction(
            land=registrar_land,
            status="pending_registrar",
        )

        self.client.force_login(admin)
        response = self.client.get(self.queue_url)

        self.assertEqual(response.status_code, 200)
        visible_ids = set(
            response.context["corrections"].values_list("pk", flat=True)
        )
        self.assertEqual(
            visible_ids,
            {patwari_case.pk, registrar_case.pk},
        )
