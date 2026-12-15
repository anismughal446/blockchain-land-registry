import re
from decimal import Decimal
from datetime import date
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.core import mail
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from app.models import (
    AdministrativeArea,
    GovernmentStaffAssignment,
    GovernmentLandParcel,
    GovernmentParcelOwnership,
    GovernmentParcelAuditLog,
    GovernmentWorkflowCase,
    GovernmentWorkflowEvent,
    FardRequest,
    Land,
    LandCourtCase,
    LandCourtOrder,
    LandCourtOrderAuditLog,
    OfficialLandRecord,
    OfficialLandRecordAuditLog,
)


User = get_user_model()


class GovernmentWorkflowTests(TestCase):
    def setUp(self):
        self.citizen = User.objects.create_user(
            username="workflow_citizen",
            password="TestPass123!",
            wallet="test-wallet-citizen",
        )
        self.other_citizen = User.objects.create_user(
            username="workflow_other",
            password="TestPass123!",
            wallet="test-wallet-other",
        )

        self.workflow_area = AdministrativeArea.objects.create(
            name="Workflow Base District",
            code="TEST-WF-BASE-DISTRICT",
            area_type="district",
        )

        self.land = Land.objects.create(
            user=self.citizen,
            area=5,
            address="Test property, Abbottabad",
            price=100000,
            survey_no="TEST-WORKFLOW-001",
            document=SimpleUploadedFile(
                "test-document.txt",
                b"test document",
                content_type="text/plain",
            ),
        )

    def test_citizen_can_submit_own_land_for_review(self):
        self.client.force_login(
            self.citizen,
            backend="django.contrib.auth.backends.ModelBackend",
        )

        response = self.client.post(
            reverse("submit-government-workflow"),
            {
                "land_id": str(self.land.pk),
                "administrative_area": str(self.workflow_area.pk),
                "citizen_remarks": "Please verify this property.",
            },
        )

        self.assertEqual(response.status_code, 302)
        workflow = GovernmentWorkflowCase.objects.get(land=self.land)
        self.assertEqual(workflow.stage, "patwari")
        self.assertEqual(workflow.status, "in_review")
        self.assertEqual(workflow.submitted_by, self.citizen)
        self.assertEqual(
            workflow.citizen_remarks,
            "Please verify this property.",
        )
        self.assertTrue(
            GovernmentWorkflowEvent.objects.filter(
                workflow=workflow,
                actor=self.citizen,
                action="submitted",
                to_stage="patwari",
            ).exists()
        )

    def test_citizen_cannot_submit_another_users_land(self):
        self.client.force_login(
            self.other_citizen,
            backend="django.contrib.auth.backends.ModelBackend",
        )

        response = self.client.post(
            reverse("submit-government-workflow"),
            {"land_id": str(self.land.pk)},
        )

        self.assertEqual(response.status_code, 302)
        self.assertFalse(
            GovernmentWorkflowCase.objects.filter(land=self.land).exists()
        )
        self.assertFalse(
            GovernmentWorkflowEvent.objects.exists()
        )

    def test_duplicate_submission_does_not_create_second_case(self):
        self.client.force_login(
            self.citizen,
            backend="django.contrib.auth.backends.ModelBackend",
        )

        url = reverse("submit-government-workflow")
        payload = {
            "land_id": str(self.land.pk),
            "administrative_area": str(self.workflow_area.pk),
        }

        self.client.post(url, payload)
        self.client.post(url, payload)

        self.assertEqual(
            GovernmentWorkflowCase.objects.filter(land=self.land).count(),
            1,
        )
        self.assertEqual(
            GovernmentWorkflowEvent.objects.filter(
                workflow__land=self.land,
                action="submitted",
            ).count(),
            1,
        )

    def test_invalid_land_id_does_not_create_workflow(self):
        self.client.force_login(
            self.citizen,
            backend="django.contrib.auth.backends.ModelBackend",
        )

        response = self.client.post(
            reverse("submit-government-workflow"),
            {"land_id": "not-a-number"},
        )

        self.assertEqual(response.status_code, 302)
        self.assertFalse(GovernmentWorkflowCase.objects.exists())
        self.assertFalse(GovernmentWorkflowEvent.objects.exists())

    def test_citizen_can_view_own_workflow_review_history(self):
        workflow = self.create_workflow()

        GovernmentWorkflowEvent.objects.create(
            workflow=workflow,
            actor=self.citizen,
            actor_role="Citizen",
            action="submitted",
            from_stage="",
            to_stage="patwari",
            remarks="Initial citizen submission note.",
        )

        GovernmentWorkflowEvent.objects.create(
            workflow=workflow,
            actor=self.create_workflow_admin(),
            actor_role="Administrator",
            action="returned",
            from_stage="patwari",
            to_stage="returned_to_citizen",
            remarks="Please upload a clearer property document.",
        )

        workflow.stage = "returned_to_citizen"
        workflow.status = "returned"
        workflow.official_remarks = (
            "Please upload a clearer property document."
        )
        workflow.save(
            update_fields=[
                "stage",
                "status",
                "official_remarks",
                "updated_at",
            ]
        )

        self.client.force_login(
            self.citizen,
            backend="django.contrib.auth.backends.ModelBackend",
        )
        response = self.client.get(reverse("my-land"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, workflow.application_no)
        self.assertContains(response, "Application Review History")
        self.assertContains(response, "Initial citizen submission note.")
        self.assertContains(
            response,
            "Please upload a clearer property document.",
        )
        self.assertContains(response, "Resubmit for Review")

    def test_citizen_my_land_does_not_show_another_users_property(self):
        other_land = Land.objects.create(
            user=self.other_citizen,
            area=7,
            address="Private test property",
            price=200000,
            survey_no="PRIVATE-OTHER-CITIZEN-999",
            document=SimpleUploadedFile(
                "other-test-document.txt",
                b"other citizen document",
                content_type="text/plain",
            ),
        )

        self.client.force_login(
            self.citizen,
            backend="django.contrib.auth.backends.ModelBackend",
        )
        response = self.client.get(reverse("my-land"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.land.survey_no)
        self.assertNotContains(response, other_land.survey_no)
        self.assertNotContains(response, "Private test property")

    def test_citizen_my_land_renders_multiple_property_maps_independently(self):
        first_boundary = {
            "type": "Polygon",
            "coordinates": [[
                [73.0470, 33.6840],
                [73.0480, 33.6840],
                [73.0480, 33.6850],
                [73.0470, 33.6840],
            ]],
        }
        second_boundary = {
            "type": "Polygon",
            "coordinates": [[
                [72.9900, 33.7000],
                [72.9910, 33.7000],
                [72.9910, 33.7010],
                [72.9900, 33.7000],
            ]],
        }

        self.land.boundary_geojson = first_boundary
        self.land.latitude = Decimal("33.6844000")
        self.land.longitude = Decimal("73.0479000")
        self.land.save(
            update_fields=[
                "boundary_geojson",
                "latitude",
                "longitude",
                "updated_at",
            ]
        )

        second_land = Land.objects.create(
            user=self.citizen,
            area=8,
            address="Second test property, Islamabad",
            price=300000,
            survey_no="TEST-MULTI-MAP-002",
            document=SimpleUploadedFile(
                "second-map-document.txt",
                b"second property document",
                content_type="text/plain",
            ),
            latitude=Decimal("33.7004000"),
            longitude=Decimal("72.9905000"),
            boundary_geojson=second_boundary,
        )

        self.client.force_login(
            self.citizen,
            backend="django.contrib.auth.backends.ModelBackend",
        )
        response = self.client.get(reverse("my-land"))

        self.assertEqual(response.status_code, 200)

        for land in (self.land, second_land):
            self.assertContains(
                response,
                'data-map-id="citizen-property-map-{}"'.format(land.pk),
            )
            self.assertContains(
                response,
                'id="citizen-property-map-{}"'.format(land.pk),
            )
            self.assertContains(
                response,
                'id="{}"'.format(land.pk),
            )

        self.assertContains(response, "73.047")
        self.assertContains(response, "72.990")
        self.assertContains(response, "TEST-MULTI-MAP-002")

    def test_my_land_fard_button_matches_latest_request_status(self):
        self.land.verfy = True
        self.land.save(update_fields=["verfy"])

        self.client.force_login(
            self.citizen,
            backend="django.contrib.auth.backends.ModelBackend",
        )

        url = reverse("my-land")

        # No previous request: initial request button should be visible.
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Request Fard")

        # Re-request is allowed only after rejected or issued requests.
        for status in ["rejected", "issued"]:
            FardRequest.objects.all().delete()
            FardRequest.objects.create(
                applicant=self.citizen,
                land=self.land,
                request_no="UI-FARD-" + status.upper(),
                purpose="Ownership Record",
                status=status,
            )

            response = self.client.get(url)
            self.assertEqual(response.status_code, 200)
            self.assertContains(response, "Request Fard Again")

        # Active review states must not show the re-request button.
        for status in ["pending", "under_review", "approved"]:
            FardRequest.objects.all().delete()
            FardRequest.objects.create(
                applicant=self.citizen,
                land=self.land,
                request_no="UI-FARD-" + status.upper(),
                purpose="Ownership Record",
                status=status,
            )

            response = self.client.get(url)
            self.assertEqual(response.status_code, 200)
            self.assertNotContains(response, "Request Fard Again")

    def test_returned_workflow_resubmission_preserves_history(self):
        workflow = self.create_workflow(stage="returned_to_citizen")
        workflow.status = "returned"
        workflow.official_remarks = "Please correct the document."
        workflow.assigned_to = self.create_workflow_admin()
        workflow.save(
            update_fields=[
                "status",
                "official_remarks",
                "assigned_to",
                "updated_at",
            ]
        )

        GovernmentWorkflowEvent.objects.create(
            workflow=workflow,
            actor=workflow.assigned_to,
            actor_role="Administrator",
            action="returned",
            from_stage="patwari",
            to_stage="returned_to_citizen",
            remarks="Please correct the document.",
        )

        old_event_count = workflow.events.count()
        old_application_no = workflow.application_no

        self.client.force_login(
            self.citizen,
            backend="django.contrib.auth.backends.ModelBackend",
        )
        response = self.client.post(
            reverse("submit-government-workflow"),
            {
                "land_id": str(self.land.pk),
                "administrative_area": str(self.workflow_area.pk),
                "citizen_remarks": "Corrected document details provided.",
            },
        )

        self.assertEqual(response.status_code, 302)

        workflow.refresh_from_db()
        self.assertEqual(workflow.stage, "patwari")
        self.assertEqual(workflow.status, "in_review")
        self.assertEqual(workflow.submitted_by, self.citizen)
        self.assertEqual(
            workflow.citizen_remarks,
            "Corrected document details provided.",
        )
        self.assertIsNone(workflow.assigned_to)
        self.assertIsNone(workflow.reviewed_at)
        self.assertEqual(workflow.official_remarks, "")
        self.assertEqual(workflow.application_no, old_application_no)
        self.assertEqual(workflow.events.count(), old_event_count + 1)

        resubmission_event = workflow.events.order_by("-pk").first()
        self.assertEqual(resubmission_event.actor, self.citizen)
        self.assertEqual(resubmission_event.action, "submitted")
        self.assertEqual(
            resubmission_event.from_stage,
            "returned_to_citizen",
        )
        self.assertEqual(resubmission_event.to_stage, "patwari")
        self.assertEqual(
            resubmission_event.remarks,
            "Corrected document details provided.",
        )

    def create_workflow(self, stage="patwari", area=None):
        return GovernmentWorkflowCase.objects.create(
            land=self.land,
            administrative_area=area or self.workflow_area,
            administrative_area_confirmed=True,
            application_no=f"GLR-TEST-{stage.upper()}-001",
            stage=stage,
            status="in_review",
            submitted_by=self.citizen,
        )

    def create_workflow_admin(self):
        return User.objects.create_user(
            username="workflow_test_admin",
            password="TestPass123!",
            wallet="test-wallet-admin",
            is_staff=True,
            is_superuser=True,
        )

    def test_superuser_can_advance_entire_approval_chain(self):
        admin = self.create_workflow_admin()
        workflow = self.create_workflow()

        self.client.force_login(
            admin,
            backend="django.contrib.auth.backends.ModelBackend",
        )

        expected_stages = [
            ("patwari", "kanungo"),
            ("kanungo", "tehsildar"),
            ("tehsildar", "registrar"),
            ("registrar", "approved"),
        ]

        for current_stage, next_stage in expected_stages:
            workflow.refresh_from_db()
            self.assertEqual(workflow.stage, current_stage)
            self.assertEqual(workflow.status, "in_review")

            response = self.client.post(
                reverse(
                    "government-workflow-detail",
                    kwargs={"pk": workflow.pk},
                ),
                {"action": "approved", "remarks": "Test approval"},
            )

            self.assertEqual(response.status_code, 302)

            workflow.refresh_from_db()
            self.assertEqual(workflow.stage, next_stage)

            expected_status = (
                "approved" if next_stage == "approved" else "in_review"
            )
            self.assertEqual(workflow.status, expected_status)

        self.assertEqual(
            GovernmentWorkflowEvent.objects.filter(
                workflow=workflow,
                action="approved",
            ).count(),
            4,
        )

    def test_rejection_requires_remarks_and_records_event(self):
        admin = self.create_workflow_admin()
        workflow = self.create_workflow()

        self.client.force_login(
            admin,
            backend="django.contrib.auth.backends.ModelBackend",
        )
        url = reverse(
            "government-workflow-detail",
            kwargs={"pk": workflow.pk},
        )

        response = self.client.post(
            url,
            {"action": "rejected", "remarks": ""},
        )
        self.assertEqual(response.status_code, 302)

        workflow.refresh_from_db()
        self.assertEqual(workflow.stage, "patwari")
        self.assertEqual(workflow.status, "in_review")
        self.assertFalse(
            GovernmentWorkflowEvent.objects.filter(
                workflow=workflow,
                action="rejected",
            ).exists()
        )

        response = self.client.post(
            url,
            {
                "action": "rejected",
                "remarks": "Property documents require further verification.",
            },
        )
        self.assertEqual(response.status_code, 302)

        workflow.refresh_from_db()
        self.assertEqual(workflow.stage, "rejected")
        self.assertEqual(workflow.status, "rejected")
        self.assertEqual(
            workflow.official_remarks,
            "Property documents require further verification.",
        )
        self.assertTrue(
            GovernmentWorkflowEvent.objects.filter(
                workflow=workflow,
                action="rejected",
                from_stage="patwari",
                to_stage="rejected",
            ).exists()
        )

    def test_return_to_citizen_records_reason_and_event(self):
        admin = self.create_workflow_admin()
        workflow = self.create_workflow()

        self.client.force_login(
            admin,
            backend="django.contrib.auth.backends.ModelBackend",
        )
        response = self.client.post(
            reverse(
                "government-workflow-detail",
                kwargs={"pk": workflow.pk},
            ),
            {
                "action": "returned",
                "remarks": "Please provide a clearer property document.",
            },
        )

        self.assertEqual(response.status_code, 302)

        workflow.refresh_from_db()
        self.assertEqual(workflow.stage, "returned_to_citizen")
        self.assertEqual(workflow.status, "returned")
        self.assertEqual(
            workflow.official_remarks,
            "Please provide a clearer property document.",
        )
        self.assertTrue(
            GovernmentWorkflowEvent.objects.filter(
                workflow=workflow,
                action="returned",
                from_stage="patwari",
                to_stage="returned_to_citizen",
            ).exists()
        )

    def test_regular_citizen_cannot_access_government_workflow_detail(self):
        workflow = self.create_workflow()
        self.client.force_login(
            self.citizen,
            backend="django.contrib.auth.backends.ModelBackend",
        )

        response = self.client.get(
            reverse(
                "government-workflow-detail",
                kwargs={"pk": workflow.pk},
            )
        )

        self.assertEqual(response.status_code, 403)


    def create_government_reviewer(
        self,
        username,
        wallet,
        role,
        area,
        active=True,
    ):
        user = User.objects.create_user(
            username=username,
            password="TestPass123!",
            wallet=wallet,
        )

        group, _ = Group.objects.get_or_create(name=role)
        user.groups.add(group)

        GovernmentStaffAssignment.objects.create(
            user=user,
            administrative_area=area,
            role=role,
            is_active=active,
        )

        return user

    def link_land_to_official_area(self, area, record_no):
        return OfficialLandRecord.objects.create(
            land=self.land,
            administrative_area=area,
            official_record_no=record_no,
            district=area.name,
            status="active",
        )

    def test_assigned_patwari_can_review_case_in_own_jurisdiction(self):
        area = AdministrativeArea.objects.create(
            name="Workflow Test District",
            code="TEST-WF-DISTRICT-001",
            area_type="district",
        )
        self.link_land_to_official_area(
            area,
            "TEST-WF-OFFICIAL-001",
        )
        workflow = self.create_workflow(area=area)

        patwari = self.create_government_reviewer(
            username="workflow_patwari_assigned",
            wallet="test-wallet-patwari-assigned",
            role="Patwari",
            area=area,
        )
        self.client.force_login(
            patwari,
            backend="django.contrib.auth.backends.ModelBackend",
        )

        response = self.client.post(
            reverse(
                "government-workflow-detail",
                kwargs={"pk": workflow.pk},
            ),
            {
                "action": "approved",
                "remarks": "Verified within assigned jurisdiction.",
            },
        )

        self.assertEqual(response.status_code, 302)
        workflow.refresh_from_db()
        self.assertEqual(workflow.stage, "kanungo")
        self.assertTrue(
            GovernmentWorkflowEvent.objects.filter(
                workflow=workflow,
                actor=patwari,
                action="approved",
                from_stage="patwari",
                to_stage="kanungo",
            ).exists()
        )

    def test_patwari_without_active_assignment_cannot_review_case(self):
        area = AdministrativeArea.objects.create(
            name="Inactive Assignment District",
            code="TEST-WF-DISTRICT-002",
            area_type="district",
        )
        self.link_land_to_official_area(
            area,
            "TEST-WF-OFFICIAL-002",
        )
        workflow = self.create_workflow(area=area)

        patwari = self.create_government_reviewer(
            username="workflow_patwari_inactive",
            wallet="test-wallet-patwari-inactive",
            role="Patwari",
            area=area,
            active=False,
        )
        self.client.force_login(
            patwari,
            backend="django.contrib.auth.backends.ModelBackend",
        )

        response = self.client.post(
            reverse(
                "government-workflow-detail",
                kwargs={"pk": workflow.pk},
            ),
            {
                "action": "approved",
                "remarks": "Attempt without active assignment.",
            },
        )

        self.assertIn(response.status_code, (403, 404))
        workflow.refresh_from_db()
        self.assertEqual(workflow.stage, "patwari")
        self.assertEqual(workflow.status, "in_review")
        self.assertFalse(
            GovernmentWorkflowEvent.objects.filter(
                workflow=workflow,
                actor=patwari,
                action="approved",
            ).exists()
        )

    def test_patwari_assigned_to_different_area_cannot_review_case(self):
        property_area = AdministrativeArea.objects.create(
            name="Property Test District",
            code="TEST-WF-DISTRICT-003",
            area_type="district",
        )
        staff_area = AdministrativeArea.objects.create(
            name="Staff Test District",
            code="TEST-WF-DISTRICT-004",
            area_type="district",
        )
        self.link_land_to_official_area(
            property_area,
            "TEST-WF-OFFICIAL-003",
        )
        workflow = self.create_workflow()

        patwari = self.create_government_reviewer(
            username="workflow_patwari_wrong_area",
            wallet="test-wallet-patwari-wrong-area",
            role="Patwari",
            area=staff_area,
        )
        self.client.force_login(
            patwari,
            backend="django.contrib.auth.backends.ModelBackend",
        )

        response = self.client.post(
            reverse(
                "government-workflow-detail",
                kwargs={"pk": workflow.pk},
            ),
            {
                "action": "approved",
                "remarks": "Attempt from another jurisdiction.",
            },
        )

        self.assertIn(response.status_code, (403, 404))
        workflow.refresh_from_db()
        self.assertEqual(workflow.stage, "patwari")
        self.assertEqual(workflow.status, "in_review")
        self.assertFalse(
            GovernmentWorkflowEvent.objects.filter(
                workflow=workflow,
                actor=patwari,
                action="approved",
            ).exists()
        )

    def test_patwari_group_without_area_assignment_cannot_review(self):
        area = AdministrativeArea.objects.create(
            name="No Assignment Test District",
            code="TEST-WF-DISTRICT-005",
            area_type="district",
        )
        self.link_land_to_official_area(
            area,
            "TEST-WF-OFFICIAL-004",
        )
        workflow = self.create_workflow()

        patwari = User.objects.create_user(
            username="workflow_patwari_no_assignment",
            password="TestPass123!",
            wallet="test-wallet-patwari-no-assignment",
        )
        group, _ = Group.objects.get_or_create(name="Patwari")
        patwari.groups.add(group)

        self.client.force_login(
            patwari,
            backend="django.contrib.auth.backends.ModelBackend",
        )
        response = self.client.post(
            reverse(
                "government-workflow-detail",
                kwargs={"pk": workflow.pk},
            ),
            {
                "action": "approved",
                "remarks": "Attempt without jurisdiction assignment.",
            },
        )

        self.assertIn(response.status_code, (403, 404))
        workflow.refresh_from_db()
        self.assertEqual(workflow.stage, "patwari")
        self.assertEqual(workflow.status, "in_review")
        self.assertFalse(
            GovernmentWorkflowEvent.objects.filter(
                workflow=workflow,
                actor=patwari,
                action="approved",
            ).exists()
        )


    def test_auditor_and_inspector_can_view_workflow_read_only(self):
        workflow = self.create_workflow()

        for role, username, wallet in (
            ("Auditor", "workflow_readonly_auditor", "wallet-readonly-auditor"),
            ("Inspector", "workflow_readonly_inspector", "wallet-readonly-inspector"),
        ):
            reviewer = self.create_government_reviewer(
                username=username,
                wallet=wallet,
                role=role,
                area=self.workflow_area,
            )

            self.client.force_login(
                reviewer,
                backend="django.contrib.auth.backends.ModelBackend",
            )

            response = self.client.get(
                reverse(
                    "government-workflow-detail",
                    kwargs={"pk": workflow.pk},
                )
            )

            self.assertEqual(response.status_code, 200)

            self.assertNotContains(
                response, "Approve / Forward to Next Stage"
            )
            self.assertNotContains(response, "Return to Citizen")
            self.assertNotContains(response, "Reject Application")
            self.assertNotContains(response, "Add Official Note")

            self.client.logout()

    def test_auditor_and_inspector_cannot_perform_workflow_actions(self):
        workflow = self.create_workflow()

        original_stage = workflow.stage
        original_status = workflow.status
        original_remarks = workflow.official_remarks
        original_assigned_to_id = workflow.assigned_to_id
        original_reviewed_at = workflow.reviewed_at
        original_event_count = workflow.events.count()

        actions = ("approved", "rejected", "returned", "note")

        for role, username, wallet in (
            ("Auditor", "workflow_action_auditor", "wallet-action-auditor"),
            ("Inspector", "workflow_action_inspector", "wallet-action-inspector"),
        ):
            reviewer = self.create_government_reviewer(
                username=username,
                wallet=wallet,
                role=role,
                area=self.workflow_area,
            )

            self.client.force_login(
                reviewer,
                backend="django.contrib.auth.backends.ModelBackend",
            )

            for action in actions:
                response = self.client.post(
                    reverse(
                        "government-workflow-detail",
                        kwargs={"pk": workflow.pk},
                    ),
                    {
                        "action": action,
                        "remarks": "Unauthorized test action.",
                    },
                )

                self.assertEqual(
                    response.status_code,
                    403,
                    msg=f"{role} unexpectedly performed action: {action}",
                )

                workflow.refresh_from_db()

                self.assertEqual(workflow.stage, original_stage)
                self.assertEqual(workflow.status, original_status)
                self.assertEqual(workflow.official_remarks, original_remarks)
                self.assertEqual(
                    workflow.assigned_to_id,
                    original_assigned_to_id,
                )
                self.assertEqual(workflow.reviewed_at, original_reviewed_at)
                self.assertEqual(
                    workflow.events.count(),
                    original_event_count,
                )

                self.assertFalse(
                    GovernmentWorkflowEvent.objects.filter(
                        workflow=workflow,
                        actor=reviewer,
                        action=action,
                    ).exists()
                )

            self.client.logout()


    def test_assigned_patwari_can_confirm_unconfirmed_area(self):
        workflow = self.create_workflow()
        workflow.administrative_area_confirmed = False
        workflow.save(update_fields=["administrative_area_confirmed"])

        reviewer = self.create_government_reviewer(
            username="area_confirm_patwari",
            wallet="wallet-area-confirm-patwari",
            role="Patwari",
            area=self.workflow_area,
        )

        self.client.force_login(
            reviewer,
            backend="django.contrib.auth.backends.ModelBackend",
        )

        response = self.client.post(
            reverse("government-workflow-detail", kwargs={"pk": workflow.pk}),
            {
                "action": "confirm_area",
                "remarks": "Jurisdiction verified by Patwari.",
            },
        )

        self.assertEqual(response.status_code, 302)

        workflow.refresh_from_db()
        self.assertTrue(workflow.administrative_area_confirmed)

        event = GovernmentWorkflowEvent.objects.get(
            workflow=workflow,
            actor=reviewer,
            action="area_confirmed",
        )
        self.assertEqual(event.from_stage, workflow.stage)
        self.assertEqual(event.to_stage, workflow.stage)
        self.assertIn("Jurisdiction verified by Patwari.", event.remarks)

    def test_assigned_government_officer_can_confirm_unconfirmed_area(self):
        workflow = self.create_workflow()
        workflow.administrative_area_confirmed = False
        workflow.save(update_fields=["administrative_area_confirmed"])

        reviewer = self.create_government_reviewer(
            username="area_confirm_gov_officer",
            wallet="wallet-area-confirm-officer",
            role="Government Officer",
            area=self.workflow_area,
        )

        self.client.force_login(
            reviewer,
            backend="django.contrib.auth.backends.ModelBackend",
        )

        response = self.client.post(
            reverse("government-workflow-detail", kwargs={"pk": workflow.pk}),
            {"action": "confirm_area", "remarks": "Official verification."},
        )

        self.assertEqual(response.status_code, 302)

        workflow.refresh_from_db()
        self.assertTrue(workflow.administrative_area_confirmed)
        self.assertTrue(
            GovernmentWorkflowEvent.objects.filter(
                workflow=workflow,
                actor=reviewer,
                action="area_confirmed",
            ).exists()
        )

    def test_superuser_can_confirm_unconfirmed_area(self):
        workflow = self.create_workflow()
        workflow.administrative_area_confirmed = False
        workflow.save(update_fields=["administrative_area_confirmed"])

        admin = self.create_workflow_admin()

        self.client.force_login(
            admin,
            backend="django.contrib.auth.backends.ModelBackend",
        )

        response = self.client.post(
            reverse("government-workflow-detail", kwargs={"pk": workflow.pk}),
            {"action": "confirm_area", "remarks": "Admin verification."},
        )

        self.assertEqual(response.status_code, 302)

        workflow.refresh_from_db()
        self.assertTrue(workflow.administrative_area_confirmed)
        self.assertTrue(
            GovernmentWorkflowEvent.objects.filter(
                workflow=workflow,
                actor=admin,
                action="area_confirmed",
            ).exists()
        )

    def test_unauthorized_roles_and_citizen_cannot_confirm_area(self):
        workflow = self.create_workflow()
        workflow.administrative_area_confirmed = False
        workflow.save(update_fields=["administrative_area_confirmed"])

        unauthorized_users = []

        for role, username, wallet in (
            ("Kanungo", "area_denied_kanungo", "wallet-area-denied-kanungo"),
            ("Tehsildar", "area_denied_tehsildar", "wallet-area-denied-tehsildar"),
            ("Land Registrar", "area_denied_registrar", "wallet-area-denied-registrar"),
            ("Inspector", "area_denied_inspector", "wallet-area-denied-inspector"),
            ("Auditor", "area_denied_auditor", "wallet-area-denied-auditor"),
        ):
            reviewer = self.create_government_reviewer(
                username=username,
                wallet=wallet,
                role=role,
                area=self.workflow_area,
            )
            unauthorized_users.append(reviewer)

        unauthorized_users.append(self.citizen)

        url = reverse(
            "government-workflow-detail",
            kwargs={"pk": workflow.pk},
        )

        for user in unauthorized_users:
            self.client.force_login(
                user,
                backend="django.contrib.auth.backends.ModelBackend",
            )

            response = self.client.post(
                url,
                {
                    "action": "confirm_area",
                    "remarks": "Unauthorized confirmation attempt.",
                },
            )

            self.assertEqual(
                response.status_code,
                403,
                msg=f"{user.username} unexpectedly confirmed the area.",
            )

            workflow.refresh_from_db()
            self.assertFalse(workflow.administrative_area_confirmed)

            self.assertFalse(
                GovernmentWorkflowEvent.objects.filter(
                    workflow=workflow,
                    actor=user,
                    action="area_confirmed",
                ).exists()
            )

            self.client.logout()

        self.assertEqual(workflow.events.count(), 0)

    def test_inactive_or_wrong_area_assignment_cannot_confirm_area(self):
        workflow = self.create_workflow()
        workflow.administrative_area_confirmed = False
        workflow.save(update_fields=["administrative_area_confirmed"])

        wrong_area = AdministrativeArea.objects.create(
            name="Different Test District",
            code="TEST-WF-DIFFERENT-DISTRICT",
            area_type="district",
        )

        inactive_reviewer = self.create_government_reviewer(
            username="area_inactive_patwari",
            wallet="wallet-area-inactive-patwari",
            role="Patwari",
            area=self.workflow_area,
            active=False,
        )

        wrong_area_reviewer = self.create_government_reviewer(
            username="area_wrong_patwari",
            wallet="wallet-area-wrong-patwari",
            role="Patwari",
            area=wrong_area,
        )

        url = reverse(
            "government-workflow-detail",
            kwargs={"pk": workflow.pk},
        )

        for reviewer in (inactive_reviewer, wrong_area_reviewer):
            self.client.force_login(
                reviewer,
                backend="django.contrib.auth.backends.ModelBackend",
            )

            response = self.client.post(
                url,
                {"action": "confirm_area", "remarks": "Test attempt."},
            )

            self.assertEqual(
                response.status_code,
                404,
                msg=f"{reviewer.username} should not access this jurisdiction.",
            )

            workflow.refresh_from_db()
            self.assertFalse(workflow.administrative_area_confirmed)

            self.assertFalse(
                GovernmentWorkflowEvent.objects.filter(
                    workflow=workflow,
                    actor=reviewer,
                    action="area_confirmed",
                ).exists()
            )

            self.client.logout()

        self.assertEqual(workflow.events.count(), 0)

    def test_already_confirmed_area_cannot_be_confirmed_again(self):
        workflow = self.create_workflow()
        self.assertTrue(workflow.administrative_area_confirmed)

        reviewer = self.create_government_reviewer(
            username="area_duplicate_patwari",
            wallet="wallet-area-duplicate-patwari",
            role="Patwari",
            area=self.workflow_area,
        )

        self.client.force_login(
            reviewer,
            backend="django.contrib.auth.backends.ModelBackend",
        )

        response = self.client.post(
            reverse("government-workflow-detail", kwargs={"pk": workflow.pk}),
            {"action": "confirm_area", "remarks": "Duplicate attempt."},
        )

        self.assertEqual(response.status_code, 403)

        workflow.refresh_from_db()
        self.assertTrue(workflow.administrative_area_confirmed)
        self.assertFalse(
            GovernmentWorkflowEvent.objects.filter(
                workflow=workflow,
                actor=reviewer,
                action="area_confirmed",
            ).exists()
        )


class CourtOrderSecurityTests(TestCase):
    def setUp(self):
        self.citizen = User.objects.create_user(
            username="court_test_citizen",
            password="TestPass123!",
            wallet="test-wallet-court-citizen",
        )

        self.tehsildar = User.objects.create_user(
            username="court_test_tehsildar",
            password="TestPass123!",
            wallet="test-wallet-court-tehsildar",
        )

        self.area = AdministrativeArea.objects.create(
            name="Court Test District",
            code="TEST-COURT-DISTRICT-001",
            area_type="district",
        )

        group, _ = Group.objects.get_or_create(name="Tehsildar")
        self.tehsildar.groups.add(group)

        GovernmentStaffAssignment.objects.create(
            user=self.tehsildar,
            administrative_area=self.area,
            role="Tehsildar",
            is_active=True,
        )

        self.land = Land.objects.create(
            user=self.citizen,
            area=5,
            address="Court test property",
            price=100000,
            survey_no="TEST-COURT-LAND-001",
            document=SimpleUploadedFile(
                "court-test-document.txt",
                b"test-only document",
                content_type="text/plain",
            ),
        )

        OfficialLandRecord.objects.create(
            land=self.land,
            administrative_area=self.area,
            official_record_no="TEST-COURT-OFFICIAL-001",
            district=self.area.name,
            status="active",
        )

        self.court_case = LandCourtCase.objects.create(
            case_number="TEST-COURT-CASE-001",
            court_name="Test District Court",
            land=self.land,
            case_type="property",
            status="active",
            created_by=self.citizen,
            source_reference="TEST-CASE-SOURCE",
        )

        self.order = LandCourtOrder.objects.create(
            court_case=self.court_case,
            order_number="TEST-COURT-ORDER-001",
            order_type="stay",
            status="active",
            blocks_transfer=True,
            source_reference="TEST-ORDER-SOURCE",
            recorded_by=self.citizen,
        )

    def test_verified_active_order_blocks_transfer(self):
        from app.views import _active_transfer_restriction_for_land

        self.order.is_verified = True
        self.order.save(update_fields=["is_verified"])

        restriction = _active_transfer_restriction_for_land(self.land)

        self.assertIsNotNone(restriction)
        self.assertEqual(restriction.pk, self.order.pk)

    def test_unverified_order_does_not_block_transfer(self):
        from app.views import _active_transfer_restriction_for_land

        self.order.is_verified = False
        self.order.save(update_fields=["is_verified"])

        self.assertIsNone(
            _active_transfer_restriction_for_land(self.land)
        )

    def test_expired_order_does_not_block_transfer(self):
        from datetime import timedelta
        from django.utils import timezone
        from app.views import _active_transfer_restriction_for_land

        self.order.is_verified = True
        self.order.effective_until = timezone.localdate() - timedelta(days=1)
        self.order.save(update_fields=["is_verified", "effective_until"])

        self.assertIsNone(
            _active_transfer_restriction_for_land(self.land)
        )

    def test_vacated_order_does_not_block_transfer(self):
        from app.views import _active_transfer_restriction_for_land

        self.order.is_verified = True
        self.order.status = "vacated"
        self.order.save(update_fields=["is_verified", "status"])

        self.assertIsNone(
            _active_transfer_restriction_for_land(self.land)
        )

    def test_release_order_does_not_block_transfer(self):
        from app.views import _active_transfer_restriction_for_land

        self.order.is_verified = True
        self.order.order_type = "release"
        self.order.save(update_fields=["is_verified", "order_type"])

        self.assertIsNone(
            _active_transfer_restriction_for_land(self.land)
        )

    def test_assigned_tehsildar_can_verify_order_and_audit_is_created(self):
        self.client.force_login(self.tehsildar, backend="django.contrib.auth.backends.ModelBackend")

        response = self.client.post(
            reverse(
                "verify-government-court-order",
                kwargs={"pk": self.order.pk},
            ),
            {
                "verification_reference": "TEST-OFFICIAL-REGISTER-001",
                "confirm_official_source": "yes",
            },
        )

        self.assertEqual(response.status_code, 302)

        self.order.refresh_from_db()
        self.assertTrue(self.order.is_verified)
        self.assertEqual(self.order.verified_by, self.tehsildar)
        self.assertIsNotNone(self.order.verified_at)
        self.assertEqual(
            self.order.verification_reference,
            "TEST-OFFICIAL-REGISTER-001",
        )

        audit = LandCourtOrderAuditLog.objects.get(
            court_order=self.order,
            action="verified",
        )
        self.assertEqual(audit.performed_by, self.tehsildar)
        self.assertEqual(
            audit.source_reference,
            "TEST-OFFICIAL-REGISTER-001",
        )

    def test_citizen_cannot_verify_court_order(self):
        self.client.force_login(self.citizen, backend="django.contrib.auth.backends.ModelBackend")

        response = self.client.post(
            reverse(
                "verify-government-court-order",
                kwargs={"pk": self.order.pk},
            ),
            {
                "verification_reference": "UNAUTHORIZED-REFERENCE",
                "confirm_official_source": "yes",
            },
        )

        self.assertEqual(response.status_code, 403)

        self.order.refresh_from_db()
        self.assertFalse(self.order.is_verified)
        self.assertIsNone(self.order.verified_by)
        self.assertFalse(
            LandCourtOrderAuditLog.objects.filter(
                court_order=self.order,
                action="verified",
            ).exists()
        )

    def test_verification_requires_reference_and_source_confirmation(self):
        self.client.force_login(self.tehsildar, backend="django.contrib.auth.backends.ModelBackend")
        url = reverse(
            "verify-government-court-order",
            kwargs={"pk": self.order.pk},
        )

        # Missing official reference must not verify the order.
        response = self.client.post(
            url,
            {
                "verification_reference": "",
                "confirm_official_source": "yes",
            },
        )
        self.assertEqual(response.status_code, 302)

        self.order.refresh_from_db()
        self.assertFalse(self.order.is_verified)

        # Reference alone is insufficient without source confirmation.
        response = self.client.post(
            url,
            {
                "verification_reference": "TEST-OFFICIAL-REGISTER-002",
                "confirm_official_source": "no",
            },
        )
        self.assertEqual(response.status_code, 302)

        self.order.refresh_from_db()
        self.assertFalse(self.order.is_verified)
        self.assertFalse(
            LandCourtOrderAuditLog.objects.filter(
                court_order=self.order,
                action="verified",
            ).exists()
        )

    def test_court_order_audit_log_cannot_be_updated_or_deleted(self):
        audit = LandCourtOrderAuditLog.objects.create(
            court_order=self.order,
            action="recorded",
            performed_by=self.citizen,
            reason="Test audit record",
            source_reference="TEST-AUDIT-REFERENCE",
        )

        audit.reason = "Attempted audit alteration"
        with self.assertRaises(ValueError):
            audit.save()

        with self.assertRaises(ValueError):
            audit.delete()

        self.assertTrue(
            LandCourtOrderAuditLog.objects.filter(pk=audit.pk).exists()
        )
        audit.refresh_from_db()
        self.assertEqual(audit.reason, "Test audit record")


class GovernmentLandParcelSecurityTests(TestCase):
    def setUp(self):
        self.officer = User.objects.create_user(
            username="parcel_security_officer",
            password="TestPass123!",
            wallet="parcel-security-officer-wallet",
        )
        self.citizen = User.objects.create_user(
            username="parcel_security_citizen",
            password="TestPass123!",
            wallet="parcel-security-citizen-wallet",
        )

        self.own_area = AdministrativeArea.objects.create(
            name="Parcel Security Assigned District",
            code="TEST-PARCEL-SEC-AREA-001",
            area_type="district",
        )
        self.other_area = AdministrativeArea.objects.create(
            name="Parcel Security Other District",
            code="TEST-PARCEL-SEC-AREA-002",
            area_type="district",
        )

        self.officer_group, _ = Group.objects.get_or_create(
            name="Government Officer"
        )
        self.officer.groups.add(self.officer_group)

        GovernmentStaffAssignment.objects.create(
            user=self.officer,
            administrative_area=self.own_area,
            role="Government Officer",
            is_active=True,
        )

        self.own_parcel = GovernmentLandParcel.objects.create(
            official_parcel_no="TEST-PARCEL-SEC-OWN-001",
            administrative_area=self.own_area,
            khasra_no="SEC-KHASRA-001",
            land_type="Agricultural",
            status="active",
        )
        self.other_parcel = GovernmentLandParcel.objects.create(
            official_parcel_no="TEST-PARCEL-SEC-OTHER-001",
            administrative_area=self.other_area,
            khasra_no="SEC-KHASRA-002",
            land_type="Agricultural",
            status="active",
        )

    def test_assigned_officer_sees_only_parcels_in_own_area(self):
        self.client.force_login(self.officer, backend="django.contrib.auth.backends.ModelBackend")

        response = self.client.get(reverse("government-land-parcels"))

        self.assertEqual(response.status_code, 200)
        visible_ids = {
            parcel.pk for parcel in response.context["parcels"]
        }
        self.assertIn(self.own_parcel.pk, visible_ids)
        self.assertNotIn(self.other_parcel.pk, visible_ids)

    def test_assigned_officer_cannot_open_parcel_in_other_area(self):
        self.client.force_login(self.officer, backend="django.contrib.auth.backends.ModelBackend")

        response = self.client.get(
            reverse(
                "government-land-parcel-detail",
                kwargs={"pk": self.other_parcel.pk},
            )
        )

        self.assertEqual(response.status_code, 404)

    def test_group_membership_without_assignment_grants_no_parcel_access(self):
        unassigned_officer = User.objects.create_user(
            username="parcel_security_unassigned",
            password="TestPass123!",
            wallet="parcel-security-unassigned-wallet",
        )
        unassigned_officer.groups.add(self.officer_group)
        self.client.force_login(unassigned_officer, backend="django.contrib.auth.backends.ModelBackend")

        list_response = self.client.get(
            reverse("government-land-parcels")
        )
        detail_response = self.client.get(
            reverse(
                "government-land-parcel-detail",
                kwargs={"pk": self.own_parcel.pk},
            )
        )

        self.assertEqual(list_response.status_code, 200)
        self.assertEqual(len(list_response.context["parcels"]), 0)
        self.assertEqual(detail_response.status_code, 404)

    def test_citizen_cannot_change_parcel_status(self):
        self.client.force_login(self.citizen, backend="django.contrib.auth.backends.ModelBackend")

        response = self.client.post(
            reverse(
                "government-land-parcel-action",
                kwargs={"pk": self.own_parcel.pk},
            ),
            {
                "action": "block",
                "reason": "Unauthorized test attempt",
            },
        )

        self.assertEqual(response.status_code, 403)

        self.own_parcel.refresh_from_db()
        self.assertEqual(self.own_parcel.status, "active")
        self.assertFalse(
            GovernmentParcelAuditLog.objects.filter(
                parcel=self.own_parcel,
            ).exists()
        )

    def test_authorized_officer_block_action_creates_audit_record(self):
        self.client.force_login(self.officer, backend="django.contrib.auth.backends.ModelBackend")

        response = self.client.post(
            reverse(
                "government-land-parcel-action",
                kwargs={"pk": self.own_parcel.pk},
            ),
            {
                "action": "block",
                "reason": "Security test: official restriction required.",
            },
        )

        self.assertEqual(response.status_code, 302)

        self.own_parcel.refresh_from_db()
        self.assertEqual(self.own_parcel.status, "blocked")

        audit = GovernmentParcelAuditLog.objects.get(
            parcel=self.own_parcel,
            action="blocked",
        )
        self.assertEqual(audit.performed_by, self.officer)
        self.assertEqual(
            audit.reason,
            "Security test: official restriction required.",
        )


class GovernmentParcelAdminPermissionTests(TestCase):
    """Ensure sensitive government parcel records cannot be mutated in Admin."""

    def test_sensitive_models_reject_admin_add_change_and_delete(self):
        request = object()

        protected_models = (
            OfficialLandRecord,
            OfficialLandRecordAuditLog,
            GovernmentLandParcel,
            GovernmentParcelOwnership,
            GovernmentParcelAuditLog,
        )

        for model in protected_models:
            with self.subTest(model=model.__name__):
                model_admin = admin.site._registry[model]

                self.assertFalse(model_admin.has_add_permission(request))
                self.assertFalse(model_admin.has_change_permission(request))
                self.assertFalse(model_admin.has_delete_permission(request))

    def test_official_land_record_audit_fields_are_read_only(self):
        model_admin = admin.site._registry[OfficialLandRecordAuditLog]

        expected_read_only_fields = (
            "record",
            "action",
            "performed_by",
            "reason",
            "previous_status",
            "new_status",
            "source_reference",
            "evidence_sha256",
            "created_at",
            "updated_at",
        )

        for field in expected_read_only_fields:
            with self.subTest(field=field):
                self.assertIn(field, model_admin.readonly_fields)

    def test_government_parcel_audit_fields_are_read_only(self):
        model_admin = admin.site._registry[GovernmentParcelAuditLog]

        expected_read_only_fields = (
            "parcel",
            "action",
            "performed_by",
            "reason",
            "blockchain_tx_hash",
            "notes",
            "created_at",
            "updated_at",
        )

        for field in expected_read_only_fields:
            with self.subTest(field=field):
                self.assertIn(field, model_admin.readonly_fields)


class GovernmentParcelOwnershipValidationTests(TestCase):
    """Test ownership share and date validation without changing database records."""

    def test_valid_share_and_dates_are_accepted(self):
        ownership = GovernmentParcelOwnership(
            owner_name="Validation Test Owner",
            share_percentage=Decimal("50.0000"),
            valid_from=date(2026, 1, 1),
            valid_until=date(2026, 12, 31),
        )

        ownership.clean()

    def test_share_below_zero_is_rejected(self):
        ownership = GovernmentParcelOwnership(
            owner_name="Validation Test Owner",
            share_percentage=Decimal("-1.0000"),
        )

        with self.assertRaises(ValidationError) as context:
            ownership.clean()

        self.assertIn("share_percentage", context.exception.message_dict)

    def test_share_above_100_is_rejected(self):
        ownership = GovernmentParcelOwnership(
            owner_name="Validation Test Owner",
            share_percentage=Decimal("100.0001"),
        )

        with self.assertRaises(ValidationError) as context:
            ownership.clean()

        self.assertIn("share_percentage", context.exception.message_dict)

    def test_valid_until_before_valid_from_is_rejected(self):
        ownership = GovernmentParcelOwnership(
            owner_name="Validation Test Owner",
            valid_from=date(2026, 12, 31),
            valid_until=date(2026, 1, 1),
        )

        with self.assertRaises(ValidationError) as context:
            ownership.clean()

        self.assertIn("valid_until", context.exception.message_dict)

    def test_missing_share_and_dates_are_allowed(self):
        ownership = GovernmentParcelOwnership(
            owner_name="Validation Test Owner",
            share_percentage=None,
            valid_from=None,
            valid_until=None,
        )

        ownership.clean()


class CourtRegistrationGuiTests(CourtOrderSecurityTests):
    """Regression tests for the court case/order registration GUI."""

    def test_authorized_tehsildar_can_open_case_registration_form(self):
        self.client.force_login(self.tehsildar, backend="django.contrib.auth.backends.ModelBackend")
        response = self.client.get(reverse("government-court-case-create"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Register Court Case")

    def test_authorized_tehsildar_can_register_case_for_mapped_land(self):
        self.client.force_login(self.tehsildar, backend="django.contrib.auth.backends.ModelBackend")
        response = self.client.post(
            reverse("government-court-case-create"),
            {
                "case_number": "TEST-COURT-CASE-GUI-002",
                "court_name": "Test District Court",
                "case_type": "property",
                "source_reference": "TEST-GUI-CASE-REF-002",
                "filed_date": date.today().isoformat(),
                "land_id": str(self.land.pk),
                "parcel_id": "",
                "order_summary": "Test registration",
                "notes": "Automated test only",
            },
        )
        self.assertEqual(response.status_code, 302)
        created = LandCourtCase.objects.get(
            case_number="TEST-COURT-CASE-GUI-002"
        )
        self.assertEqual(created.created_by, self.tehsildar)
        self.assertEqual(created.land_id, self.land.pk)

    def test_citizen_cannot_register_court_case(self):
        self.client.force_login(self.citizen, backend="django.contrib.auth.backends.ModelBackend")
        response = self.client.post(
            reverse("government-court-case-create"),
            {
                "case_number": "TEST-UNAUTHORIZED-CASE",
                "court_name": "Test Court",
                "case_type": "property",
                "source_reference": "TEST-UNAUTHORIZED-REF",
                "land_id": str(self.land.pk),
            },
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(
            LandCourtCase.objects.filter(
                case_number="TEST-UNAUTHORIZED-CASE"
            ).exists()
        )

    def test_case_registration_requires_exactly_one_linked_record(self):
        self.client.force_login(self.tehsildar, backend="django.contrib.auth.backends.ModelBackend")
        response = self.client.post(
            reverse("government-court-case-create"),
            {
                "case_number": "TEST-CASE-NO-LINK",
                "court_name": "Test Court",
                "case_type": "property",
                "source_reference": "TEST-CASE-NO-LINK-REF",
                "land_id": "",
                "parcel_id": "",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Select exactly one")
        self.assertFalse(
            LandCourtCase.objects.filter(
                case_number="TEST-CASE-NO-LINK"
            ).exists()
        )

    def test_authorized_tehsildar_records_order_as_unverified_with_audit(self):
        self.client.force_login(self.tehsildar, backend="django.contrib.auth.backends.ModelBackend")
        response = self.client.post(
            reverse(
                "government-court-order-create",
                kwargs={"pk": self.court_case.pk},
            ),
            {
                "order_number": "TEST-COURT-ORDER-GUI-002",
                "order_type": "stay",
                "source_reference": "TEST-GUI-ORDER-REF-002",
                "issued_date": date.today().isoformat(),
                "effective_from": date.today().isoformat(),
                "effective_until": "",
                "blocks_transfer": "on",
                "notes": "Automated test only",
            },
        )
        self.assertEqual(response.status_code, 302)
        order = LandCourtOrder.objects.get(
            court_case=self.court_case,
            order_number="TEST-COURT-ORDER-GUI-002",
        )
        self.assertFalse(order.is_verified)
        self.assertIsNone(order.verified_by)
        self.assertEqual(order.recorded_by, self.tehsildar)
        self.assertTrue(order.blocks_transfer)
        self.assertTrue(
            LandCourtOrderAuditLog.objects.filter(
                court_order=order,
                action="recorded",
                performed_by=self.tehsildar,
                source_reference="TEST-GUI-ORDER-REF-002",
            ).exists()
        )

    def test_citizen_cannot_register_court_order(self):
        self.client.force_login(self.citizen, backend="django.contrib.auth.backends.ModelBackend")
        response = self.client.post(
            reverse(
                "government-court-order-create",
                kwargs={"pk": self.court_case.pk},
            ),
            {
                "order_number": "TEST-UNAUTHORIZED-ORDER",
                "order_type": "stay",
                "source_reference": "TEST-UNAUTHORIZED-ORDER-REF",
                "issued_date": date.today().isoformat(),
            },
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(
            LandCourtOrder.objects.filter(
                court_case=self.court_case,
                order_number="TEST-UNAUTHORIZED-ORDER",
            ).exists()
        )

    def test_duplicate_order_number_is_rejected(self):
        self.client.force_login(self.tehsildar, backend="django.contrib.auth.backends.ModelBackend")
        response = self.client.post(
            reverse(
                "government-court-order-create",
                kwargs={"pk": self.court_case.pk},
            ),
            {
                "order_number": self.order.order_number,
                "order_type": "stay",
                "source_reference": "TEST-DUPLICATE-ORDER-REF",
                "issued_date": date.today().isoformat(),
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "already registered")
        self.assertEqual(
            LandCourtOrder.objects.filter(
                court_case=self.court_case,
                order_number=self.order.order_number,
            ).count(),
            1,
        )


class CourtRolePermissionTests(CourtOrderSecurityTests):
    """GUI permissions for court staff, citizens, and superusers."""

    def setUp(self):
        super().setUp()
        self.auditor = self._create_staff("court_test_auditor", "Auditor")
        self.judge = self._create_staff("court_test_judge", "Judge")

    def _create_staff(self, username, role):
        user = User.objects.create_user(
            username=username,
            password="TestPass123!",
            wallet="test-wallet-" + username,
        )
        group, _ = Group.objects.get_or_create(name=role)
        user.groups.add(group)
        GovernmentStaffAssignment.objects.create(
            user=user,
            administrative_area=self.area,
            role=role,
            is_active=True,
        )
        return user

    def _case_list(self):
        return self.client.get(reverse("government-court-cases"))

    def _case_detail(self):
        return self.client.get(
            reverse(
                "government-court-case-detail",
                kwargs={"pk": self.court_case.pk},
            )
        )

    def test_auditor_has_read_only_court_access(self):
        self.client.force_login(self.auditor)
        listing = self._case_list()
        detail = self._case_detail()

        self.assertEqual(listing.status_code, 200)
        self.assertEqual(detail.status_code, 200)
        self.assertNotContains(listing, "Register Court Case")
        self.assertNotContains(detail, "Record Court Order")

    def test_judge_has_read_only_court_access(self):
        self.client.force_login(self.judge)
        listing = self._case_list()
        detail = self._case_detail()

        self.assertEqual(listing.status_code, 200)
        self.assertEqual(detail.status_code, 200)
        self.assertNotContains(listing, "Register Court Case")
        self.assertNotContains(detail, "Record Court Order")

    def test_tehsildar_can_see_court_management_actions(self):
        self.client.force_login(self.tehsildar)
        listing = self._case_list()
        detail = self._case_detail()

        self.assertEqual(listing.status_code, 200)
        self.assertEqual(detail.status_code, 200)
        self.assertContains(listing, "Register Court Case")
        self.assertContains(detail, "Record Court Order")

    def test_citizen_cannot_access_government_court_pages(self):
        self.client.force_login(self.citizen)

        self.assertEqual(self._case_list().status_code, 403)
        self.assertEqual(self._case_detail().status_code, 403)

    def test_superuser_can_see_court_management_actions(self):
        admin = User.objects.create_user(
            username="court_test_superuser",
            password="TestPass123!",
            wallet="test-wallet-court-superuser",
        )
        admin.is_staff = True
        admin.is_superuser = True
        admin.save(update_fields=["is_staff", "is_superuser"])

        self.client.force_login(admin)
        listing = self._case_list()
        detail = self._case_detail()

        self.assertEqual(listing.status_code, 200)
        self.assertEqual(detail.status_code, 200)
        self.assertContains(listing, "Register Court Case")
        self.assertContains(detail, "Record Court Order")


class PropertyRegistrationValidationTests(TestCase):
    """Regression tests for citizen property registration."""

    def setUp(self):
        import tempfile
        from django.test import override_settings

        self.media_dir = tempfile.TemporaryDirectory()
        self.media_settings = override_settings(
            MEDIA_ROOT=self.media_dir.name
        )
        self.media_settings.enable()

        self.user = User.objects.create_user(
            username="property_registration_test",
            password="TestPass123!",
            email="property-test@example.com",
            cnic="1234567890123",
            wallet="property-registration-test-wallet",
        )

        self.url = reverse("user-add-land")

    def tearDown(self):
        try:
            self.media_settings.disable()
            self.media_dir.cleanup()
        finally:
            super().tearDown()

    def valid_payload(self):
        return {
            "area": "2500",
            "price": "8500000",
            "address": "House 12, Sector G-11, Islamabad",
            "survey": "TEST-PLOT-001",
        }

    def valid_pdf(self):
        return SimpleUploadedFile(
            "property-test.pdf",
            b"%PDF-1.4\nTest PDF fixture\n%%EOF\n",
            content_type="application/pdf",
        )

    def test_valid_pdf_registers_property_for_logged_in_user(self):
        self.client.force_login(self.user, backend="django.contrib.auth.backends.ModelBackend")

        payload = self.valid_payload()
        payload["document"] = self.valid_pdf()
        response = self.client.post(self.url, payload)

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, reverse("my-land"))

        land = Land.objects.get(user=self.user)
        self.assertEqual(land.area, 2500)
        self.assertEqual(land.price, 8500000)
        self.assertEqual(
            land.address,
            "House 12, Sector G-11, Islamabad",
        )
        self.assertEqual(land.survey_no, "TEST-PLOT-001")
        self.assertTrue(land.document.name.endswith(".pdf"))

    def test_property_registers_with_map_pin_and_polygon(self):
        self.client.force_login(
            self.user,
            backend="django.contrib.auth.backends.ModelBackend",
        )

        payload = self.valid_payload()
        payload.update({
            "latitude": "33.6844000",
            "longitude": "73.0479000",
            "boundary_geojson": (
                '{"type":"Polygon","coordinates":[['
                '[73.0470,33.6840],'
                '[73.0480,33.6840],'
                '[73.0480,33.6850],'
                '[73.0470,33.6840]'
                ']]}'
            ),
            "document": self.valid_pdf(),
        })

        response = self.client.post(self.url, payload)

        self.assertEqual(response.status_code, 302)
        land = Land.objects.get(user=self.user)
        self.assertEqual(str(land.latitude), "33.6844000")
        self.assertEqual(str(land.longitude), "73.0479000")
        self.assertEqual(land.boundary_geojson["type"], "Polygon")
        self.assertEqual(land.area, 2500)

    def test_property_registration_without_map_data_remains_supported(self):
        self.client.force_login(
            self.user,
            backend="django.contrib.auth.backends.ModelBackend",
        )

        payload = self.valid_payload()
        payload["document"] = self.valid_pdf()

        response = self.client.post(self.url, payload)

        self.assertEqual(response.status_code, 302)
        land = Land.objects.get(user=self.user)
        self.assertIsNone(land.latitude)
        self.assertIsNone(land.longitude)
        self.assertIsNone(land.boundary_geojson)

    def test_incomplete_map_pin_is_rejected(self):
        self.client.force_login(
            self.user,
            backend="django.contrib.auth.backends.ModelBackend",
        )

        payload = self.valid_payload()
        payload.update({
            "latitude": "33.6844",
            "document": self.valid_pdf(),
        })

        response = self.client.post(self.url, payload)

        self.assertEqual(response.status_code, 400)
        self.assertContains(response, "both the map latitude and longitude", status_code=400)
        self.assertFalse(Land.objects.filter(user=self.user).exists())

    def test_out_of_range_map_pin_is_rejected(self):
        self.client.force_login(
            self.user,
            backend="django.contrib.auth.backends.ModelBackend",
        )

        payload = self.valid_payload()
        payload.update({
            "latitude": "95",
            "longitude": "73.0479",
            "document": self.valid_pdf(),
        })

        response = self.client.post(self.url, payload)

        self.assertEqual(response.status_code, 400)
        self.assertContains(response, "latitude must be between", status_code=400)
        self.assertFalse(Land.objects.filter(user=self.user).exists())

    def test_geojson_at_maximum_size_is_accepted(self):
        import json
        from app.views import UserAddLand

        boundary = {
            "type": "Polygon",
            "coordinates": [[
                [73.0470, 33.6840],
                [73.0480, 33.6840],
                [73.0480, 33.6850],
                [73.0470, 33.6840],
            ]],
        }

        compact = json.dumps(boundary, separators=(",", ":"))
        maximum = UserAddLand.MAX_BOUNDARY_JSON_SIZE
        self.assertLess(len(compact.encode("utf-8")), maximum)

        padding = maximum - len(compact.encode("utf-8"))
        boundary_raw = compact[:1] + (" " * padding) + compact[1:]

        self.assertEqual(len(boundary_raw.encode("utf-8")), maximum)

        latitude, longitude, parsed = UserAddLand.parse_map_submission(
            "", "", boundary_raw
        )

        self.assertIsNone(latitude)
        self.assertIsNone(longitude)
        self.assertEqual(parsed["type"], "Polygon")

    def test_geojson_exceeding_maximum_size_is_rejected(self):
        import json
        from app.views import UserAddLand

        boundary = {
            "type": "Polygon",
            "coordinates": [[
                [73.0470, 33.6840],
                [73.0480, 33.6840],
                [73.0480, 33.6850],
                [73.0470, 33.6840],
            ]],
        }

        compact = json.dumps(boundary, separators=(",", ":"))
        maximum = UserAddLand.MAX_BOUNDARY_JSON_SIZE

        padding = maximum + 1 - len(compact.encode("utf-8"))
        boundary_raw = compact[:1] + (" " * padding) + compact[1:]

        self.assertEqual(len(boundary_raw.encode("utf-8")), maximum + 1)

        with self.assertRaisesMessage(
            ValueError, "The property boundary is too large."
        ):
            UserAddLand.parse_map_submission("", "", boundary_raw)

    def test_malformed_boundary_geojson_is_rejected(self):
        self.client.force_login(
            self.user,
            backend="django.contrib.auth.backends.ModelBackend",
        )

        payload = self.valid_payload()
        payload.update({
            "boundary_geojson": '{"type":"Polygon","coordinates":',
            "document": self.valid_pdf(),
        })

        response = self.client.post(self.url, payload)

        self.assertEqual(response.status_code, 400)
        self.assertContains(response, "invalid GeoJSON", status_code=400)
        self.assertFalse(Land.objects.filter(user=self.user).exists())

    def test_unclosed_boundary_ring_is_rejected(self):
        self.client.force_login(
            self.user,
            backend="django.contrib.auth.backends.ModelBackend",
        )

        payload = self.valid_payload()
        payload.update({
            "boundary_geojson": (
                '{"type":"Polygon","coordinates":[['
                '[73.0470,33.6840],'
                '[73.0480,33.6840],'
                '[73.0480,33.6850],'
                '[73.0470,33.6850]'
                ']]}'
            ),
            "document": self.valid_pdf(),
        })

        response = self.client.post(self.url, payload)

        self.assertEqual(response.status_code, 400)
        self.assertContains(response, "must be closed", status_code=400)
        self.assertFalse(Land.objects.filter(user=self.user).exists())

    def test_self_intersecting_polygon_is_rejected(self):
        from app.views import UserAddLand

        boundary = {
            "type": "Polygon",
            "coordinates": [[
                [0, 0],
                [4, 4],
                [0, 4],
                [3, 0],
                [0, 0],
            ]],
        }

        with self.assertRaisesMessage(ValueError, "must not cross or touch itself"):
            UserAddLand.parse_map_submission(
                "", "", __import__("json").dumps(boundary)
            )

    def test_map_pin_on_polygon_boundary_is_accepted(self):
        import json
        from app.views import UserAddLand

        boundary = {
            "type": "Polygon",
            "coordinates": [[
                [73.0470, 33.6840],
                [73.0490, 33.6840],
                [73.0480, 33.6860],
                [73.0470, 33.6840],
            ]],
        }

        latitude, longitude, parsed = UserAddLand.parse_map_submission(
            "33.6840",
            "73.0480",
            json.dumps(boundary),
        )

        self.assertEqual(latitude, Decimal("33.6840"))
        self.assertEqual(longitude, Decimal("73.0480"))
        self.assertEqual(parsed["type"], "Polygon")

    def test_zero_area_polygon_is_rejected(self):
        from app.views import UserAddLand
        import json

        boundary = {
            "type": "Polygon",
            "coordinates": [[
                [73.0470, 33.6840],
                [73.0480, 33.6840],
                [73.0490, 33.6840],
                [73.0470, 33.6840],
            ]],
        }

        with self.assertRaisesMessage(ValueError, "enclose an area"):
            UserAddLand.parse_map_submission("", "", json.dumps(boundary))

    def test_consecutive_duplicate_polygon_points_are_rejected(self):
        from app.views import UserAddLand
        import json

        boundary = {
            "type": "Polygon",
            "coordinates": [[
                [73.0470, 33.6840],
                [73.0480, 33.6840],
                [73.0480, 33.6840],
                [73.0480, 33.6850],
                [73.0470, 33.6840],
            ]],
        }

        with self.assertRaisesMessage(ValueError, "consecutive duplicate"):
            UserAddLand.parse_map_submission("", "", json.dumps(boundary))

    def test_map_pin_outside_polygon_is_rejected(self):
        from app.views import UserAddLand
        import json

        boundary = {
            "type": "Polygon",
            "coordinates": [[
                [73.0470, 33.6840],
                [73.0480, 33.6840],
                [73.0480, 33.6850],
                [73.0470, 33.6840],
            ]],
        }

        with self.assertRaisesMessage(ValueError, "must be inside"):
            UserAddLand.parse_map_submission(
                "33.6900", "73.0500", json.dumps(boundary)
            )

    def test_polygon_with_unsupported_interior_ring_is_rejected(self):
        from app.views import UserAddLand
        import json

        boundary = {
            "type": "Polygon",
            "coordinates": [
                [
                    [73.0470, 33.6840],
                    [73.0500, 33.6840],
                    [73.0500, 33.6870],
                    [73.0470, 33.6840],
                ],
                [
                    [73.0480, 33.6850],
                    [73.0490, 33.6850],
                    [73.0480, 33.6850],
                ],
            ],
        }

        with self.assertRaisesMessage(ValueError, "one exterior ring"):
            UserAddLand.parse_map_submission("", "", json.dumps(boundary))

    def test_zero_area_is_rejected_without_creating_property(self):
        self.client.force_login(self.user, backend="django.contrib.auth.backends.ModelBackend")
        payload = self.valid_payload()
        payload["area"] = "0"

        response = self.client.post(self.url, payload)

        self.assertEqual(response.status_code, 400)
        self.assertContains(
            response,
            "greater than zero",
            status_code=400,
        )
        self.assertContains(
            response,
            'value="0"',
            status_code=400,
        )
        self.assertFalse(Land.objects.filter(user=self.user).exists())

    def test_missing_document_is_rejected(self):
        self.client.force_login(self.user, backend="django.contrib.auth.backends.ModelBackend")

        response = self.client.post(
            self.url,
            self.valid_payload(),
        )

        self.assertEqual(response.status_code, 400)
        self.assertContains(
            response,
            "supporting land document",
            status_code=400,
        )
        self.assertFalse(Land.objects.filter(user=self.user).exists())

    def test_unsupported_document_extension_is_rejected(self):
        self.client.force_login(self.user, backend="django.contrib.auth.backends.ModelBackend")

        invalid_file = SimpleUploadedFile(
            "property-test.txt",
            b"Not a supported land document",
            content_type="text/plain",
        )

        payload = self.valid_payload()
        payload["document"] = invalid_file
        response = self.client.post(self.url, payload)

        self.assertEqual(response.status_code, 400)
        self.assertContains(
            response,
            "PDF, JPG, JPEG or PNG",
            status_code=400,
        )
        self.assertFalse(Land.objects.filter(user=self.user).exists())

    def test_anonymous_user_cannot_register_property(self):
        payload = self.valid_payload()
        payload["document"] = self.valid_pdf()
        response = self.client.post(self.url, payload)

        self.assertEqual(response.status_code, 302)
        self.assertFalse(Land.objects.exists())

    def test_non_numeric_price_is_rejected(self):
        self.client.force_login(self.user, backend="django.contrib.auth.backends.ModelBackend")

        payload = self.valid_payload()
        payload["price"] = "invalid-price"
        payload["document"] = self.valid_pdf()

        response = self.client.post(self.url, payload)

        self.assertEqual(response.status_code, 400)
        self.assertContains(
            response,
            "whole numbers",
            status_code=400,
        )
        self.assertFalse(Land.objects.filter(user=self.user).exists())

    def test_pdf_with_invalid_signature_is_rejected(self):
        self.client.force_login(self.user, backend="django.contrib.auth.backends.ModelBackend")

        payload = self.valid_payload()
        payload["document"] = SimpleUploadedFile(
            "fake-document.pdf",
            b"This is not a PDF document",
            content_type="application/pdf",
        )

        response = self.client.post(self.url, payload)

        self.assertEqual(response.status_code, 400)
        self.assertContains(
            response,
            "valid PDF",
            status_code=400,
        )
        self.assertFalse(Land.objects.filter(user=self.user).exists())

    def test_empty_document_is_rejected(self):
        self.client.force_login(self.user, backend="django.contrib.auth.backends.ModelBackend")

        payload = self.valid_payload()
        payload["document"] = SimpleUploadedFile(
            "empty-document.pdf",
            b"",
            content_type="application/pdf",
        )

        response = self.client.post(self.url, payload)

        self.assertEqual(response.status_code, 400)
        self.assertContains(
            response,
            "empty",
            status_code=400,
        )
        self.assertFalse(Land.objects.filter(user=self.user).exists())

    def test_document_larger_than_10_mb_is_rejected(self):
        self.client.force_login(self.user, backend="django.contrib.auth.backends.ModelBackend")

        payload = self.valid_payload()
        payload["document"] = SimpleUploadedFile(
            "large-document.pdf",
            b"%PDF-" + (b"x" * (10 * 1024 * 1024)),
            content_type="application/pdf",
        )

        response = self.client.post(self.url, payload)

        self.assertEqual(response.status_code, 400)
        self.assertContains(
            response,
            "must not exceed 10 MB",
            status_code=400,
        )
        self.assertFalse(Land.objects.filter(user=self.user).exists())


class VerifyUserSecurityTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            username="verify_security_admin",
            password="TestPass123!",
            wallet="verify-security-admin-wallet",
            cnic="1111111111111",
        )

        self.pending_user = User.objects.create_user(
            username="verify_security_pending",
            password="TestPass123!",
            wallet="verify-security-pending-wallet",
            cnic="2222222222222",
            is_active=False,
        )

        self.citizen = User.objects.create_user(
            username="verify_security_citizen",
            password="TestPass123!",
            wallet="verify-security-citizen-wallet",
            cnic="4444444444444",
            is_active=True,
        )

        self.url = reverse("verify-user")

    def test_get_request_never_activates_user(self):
        self.client.force_login(self.admin, backend="django.contrib.auth.backends.ModelBackend")

        response = self.client.get(
            self.url,
            {"q": str(self.pending_user.pk)},
        )

        self.assertEqual(response.status_code, 200)

        self.pending_user.refresh_from_db()
        self.assertFalse(self.pending_user.is_active)

    def test_superuser_can_activate_user_using_post(self):
        self.client.force_login(self.admin, backend="django.contrib.auth.backends.ModelBackend")

        response = self.client.post(
            self.url,
            {"user_id": str(self.pending_user.pk)},
        )

        self.assertRedirects(response, self.url)

        self.pending_user.refresh_from_db()
        self.assertTrue(self.pending_user.is_active)

    def test_invalid_user_id_does_not_activate_any_account(self):
        self.client.force_login(self.admin, backend="django.contrib.auth.backends.ModelBackend")

        response = self.client.post(
            self.url,
            {"user_id": "invalid-id"},
        )

        self.assertRedirects(response, self.url)

        self.pending_user.refresh_from_db()
        self.assertFalse(self.pending_user.is_active)

    def test_missing_user_id_does_not_change_accounts(self):
        self.client.force_login(self.admin, backend="django.contrib.auth.backends.ModelBackend")

        response = self.client.post(self.url, {})

        self.assertRedirects(response, self.url)

        self.pending_user.refresh_from_db()
        self.assertFalse(self.pending_user.is_active)

    def test_superuser_account_cannot_be_targeted(self):
        target_admin = User.objects.create_superuser(
            username="verify_security_target_admin",
            password="TestPass123!",
            wallet="verify-security-target-admin-wallet",
            cnic="3333333333333",
        )

        self.client.force_login(self.admin, backend="django.contrib.auth.backends.ModelBackend")

        response = self.client.post(
            self.url,
            {"user_id": str(target_admin.pk)},
        )

        self.assertRedirects(response, self.url)

        target_admin.refresh_from_db()
        self.assertTrue(target_admin.is_superuser)

    def test_non_superuser_cannot_access_verification_page(self):
        self.client.force_login(self.citizen, backend="django.contrib.auth.backends.ModelBackend")

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 403)

    def test_non_superuser_cannot_activate_accounts(self):
        self.client.force_login(self.citizen, backend="django.contrib.auth.backends.ModelBackend")

        response = self.client.post(
            self.url,
            {"user_id": str(self.pending_user.pk)},
        )

        self.assertEqual(response.status_code, 403)

        self.pending_user.refresh_from_db()
        self.assertFalse(self.pending_user.is_active)

    def test_csrf_protection_rejects_post_without_token(self):
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.admin, backend="django.contrib.auth.backends.ModelBackend")

        response = csrf_client.post(
            self.url,
            {"user_id": str(self.pending_user.pk)},
        )

        self.assertEqual(response.status_code, 403)

        self.pending_user.refresh_from_db()
        self.assertFalse(self.pending_user.is_active)


class LogoutSecurityTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="logout_security_user",
            password="TestPass123!",
            wallet="logout-security-test-wallet",
        )
        self.url = reverse("logout")

    def test_logout_url_resolves_to_canonical_endpoint(self):
        self.assertEqual(self.url, "/accounts/logout/")

    def test_get_request_cannot_log_out_authenticated_user(self):
        self.client.force_login(
            self.user,
            backend="django.contrib.auth.backends.ModelBackend",
        )

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 405)
        self.assertIn("_auth_user_id", self.client.session)

    def test_post_request_logs_out_authenticated_user(self):
        self.client.force_login(
            self.user,
            backend="django.contrib.auth.backends.ModelBackend",
        )

        response = self.client.post(self.url)

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], reverse("login"))
        self.assertNotIn("_auth_user_id", self.client.session)

    def test_post_without_csrf_token_is_rejected(self):
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(
            self.user,
            backend="django.contrib.auth.backends.ModelBackend",
        )

        response = csrf_client.post(self.url)

        self.assertEqual(response.status_code, 403)
        self.assertIn("_auth_user_id", csrf_client.session)

    def test_anonymous_user_can_post_logout_without_error(self):
        response = self.client.post(self.url)

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], reverse("login"))
        self.assertNotIn("_auth_user_id", self.client.session)



@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    DEFAULT_FROM_EMAIL="noreply@example.com",
)
class PasswordSecurityTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="password_security_user",
            password="InitialSecurePass!938",
            email="password-security@example.com",
            cnic="3520212345671",
            wallet="password-security-test-wallet",
        )

    def test_password_change_requires_authentication(self):
        response = self.client.get(reverse("password_change"))

        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response["Location"])

    def test_authenticated_user_can_change_password(self):
        self.client.force_login(
            self.user,
            backend="django.contrib.auth.backends.ModelBackend",
        )

        response = self.client.post(
            reverse("password_change"),
            {
                "old_password": "InitialSecurePass!938",
                "new_password1": "ChangedSecurePass!482",
                "new_password2": "ChangedSecurePass!482",
            },
        )

        self.assertRedirects(response, reverse("password_change_done"))
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("ChangedSecurePass!482"))
        self.assertEqual(
            str(self.client.session["_auth_user_id"]),
            str(self.user.pk),
        )

    def test_password_reset_pages_render(self):
        response = self.client.get(reverse("password_reset"))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(
            response,
            "registration/password_reset_form.html",
        )

    def test_password_reset_sends_email_for_matching_account(self):
        response = self.client.post(
            reverse("password_reset"),
            {"email": self.user.email},
        )

        self.assertRedirects(response, reverse("password_reset_done"))
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(
            mail.outbox[0].to,
            [self.user.email],
        )
        self.assertIn("password reset", mail.outbox[0].subject.lower())
        self.assertIn("/accounts/reset/", mail.outbox[0].body)

    def test_unknown_email_does_not_reveal_account_existence(self):
        response = self.client.post(
            reverse("password_reset"),
            {"email": "not-registered@example.com"},
        )

        self.assertRedirects(response, reverse("password_reset_done"))
        self.assertEqual(len(mail.outbox), 0)

    def test_valid_reset_link_allows_password_change(self):
        self.client.post(
            reverse("password_reset"),
            {"email": self.user.email},
        )

        self.assertEqual(len(mail.outbox), 1)

        match = re.search(
            r"http://testserver(/accounts/reset/[^\s]+)",
            mail.outbox[0].body,
        )
        self.assertIsNotNone(match, "Reset URL was not found in the email.")

        reset_path = match.group(1)

        # Django redirects valid reset links to a session-backed
        # set-password URL before displaying the password form.
        response = self.client.get(reset_path, follow=True)

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(
            response,
            "registration/password_reset_confirm.html",
        )

        response = self.client.post(
            response.request["PATH_INFO"],
            {
                "new_password1": "ResetSecurePass!582",
                "new_password2": "ResetSecurePass!582",
            },
        )

        self.assertRedirects(
            response,
            reverse("password_reset_complete"),
        )
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("ResetSecurePass!582"))

    def test_invalid_reset_token_does_not_allow_password_change(self):
        self.client.post(
            reverse("password_reset"),
            {"email": self.user.email},
        )

        match = re.search(
            r"http://testserver(/accounts/reset/[^\s]+)",
            mail.outbox[0].body,
        )
        self.assertIsNotNone(match)

        reset_path = match.group(1)
        invalid_path = reset_path.rsplit("/", 2)[0] + "/invalid-token/"

        response = self.client.get(invalid_path)

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.context["validlink"])

    def test_password_reset_post_requires_csrf_token(self):
        csrf_client = Client(enforce_csrf_checks=True)

        response = csrf_client.get(reverse("password_reset"))
        self.assertEqual(response.status_code, 200)

        response = csrf_client.post(
            reverse("password_reset"),
            {"email": self.user.email},
        )

        self.assertEqual(response.status_code, 403)
        self.assertEqual(len(mail.outbox), 0)

    def test_password_change_invalidates_other_sessions(self):
        self.client.force_login(
            self.user,
            backend="django.contrib.auth.backends.ModelBackend",
        )

        second_client = Client()
        second_client.force_login(
            self.user,
            backend="django.contrib.auth.backends.ModelBackend",
        )

        response = self.client.post(
            reverse("password_change"),
            {
                "old_password": "InitialSecurePass!938",
                "new_password1": "ChangedSecurePass!482",
                "new_password2": "ChangedSecurePass!482",
            },
        )

        self.assertRedirects(response, reverse("password_change_done"))

        # Current session should remain authenticated.
        self.assertIn("_auth_user_id", self.client.session)

        # The second session should be logged out on its next request.
        second_response = second_client.get(reverse("password_change"))

        self.assertEqual(second_response.status_code, 302)
        self.assertIn(reverse("login"), second_response["Location"])
        self.assertNotIn("_auth_user_id", second_client.session)

    def test_password_reset_invalidates_other_sessions(self):
        second_client = Client()
        second_client.force_login(
            self.user,
            backend="django.contrib.auth.backends.ModelBackend",
        )

        self.client.post(
            reverse("password_reset"),
            {"email": self.user.email},
        )

        self.assertEqual(len(mail.outbox), 1)

        match = re.search(
            r"http://testserver(/accounts/reset/[^\s]+)",
            mail.outbox[0].body,
        )
        self.assertIsNotNone(match, "Reset URL was not found in the email.")

        response = self.client.get(match.group(1), follow=True)
        self.assertEqual(response.status_code, 200)

        response = self.client.post(
            response.request["PATH_INFO"],
            {
                "new_password1": "ResetSecurePass!582",
                "new_password2": "ResetSecurePass!582",
            },
        )

        self.assertRedirects(
            response,
            reverse("password_reset_complete"),
        )

        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("ResetSecurePass!582"))

        # The second session should be invalidated after password reset.
        second_response = second_client.get(reverse("password_change"))

        self.assertEqual(second_response.status_code, 302)
        self.assertIn(reverse("login"), second_response["Location"])
        self.assertNotIn("_auth_user_id", second_client.session)
