from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase

from app import models

B = "django.contrib.auth.backends.ModelBackend"
ACTION_URL = "/government/land-record/{}/action/"
DETAIL_URL = "/government/land-record/{}/"


class OfficialRecordActionTests(TestCase):
    def setUp(self):
        self.area = models.AdministrativeArea.objects.create(
            name="Action-Area", area_type="district", is_active=True, code="AA1"
        )
        self.other = models.AdministrativeArea.objects.create(
            name="Action-Other", area_type="district", is_active=True, code="AA2"
        )
        self.citizen = self._user("action_citizen", "41")
        self.officer = self._staff(
            "action_officer", "Government Officer", "42", self.area
        )
        self.patwari = self._staff(
            "action_patwari", "Patwari", "43", self.area
        )
        self.land = self._land("ACTION-1", self.area)
        self.record = self._record(self.land, "ACTION-OLR-1")

    def _user(self, name, n):
        return models.User.objects.create_user(
            username=name, password="x", wallet="w" + n, cnic=n * 7
        )

    def _staff(self, name, role, n, area):
        user = self._user(name, n)
        user.groups.add(Group.objects.get_or_create(name=role)[0])
        models.GovernmentStaffAssignment.objects.create(
            user=user, administrative_area=area, role=role
        )
        return user

    def _land(self, survey, area):
        land = models.Land.objects.create(
            user=self.citizen,
            area=1,
            address="Action address " + survey,
            price=1,
            survey_no=survey,
            verfy=True,
            document=SimpleUploadedFile("action.txt", b"test"),
        )
        models.GovernmentWorkflowCase.objects.create(
            land=land,
            administrative_area=area,
            administrative_area_confirmed=True,
            application_no="APP-" + survey,
            stage="approved",
            status="approved",
            submitted_by=self.citizen,
        )
        return land

    def _record(self, land, number, status="active", verified=False):
        return models.OfficialLandRecord.objects.create(
            land=land,
            administrative_area=land.government_workflow.administrative_area,
            official_record_no=number,
            status=status,
            government_verified=verified,
            source_reference="Revenue Register " + number,
        )

    def _verify(self, **extra):
        data = {
            "action": "verify",
            "reason": "Checked against official revenue register.",
        }
        data.update(extra)
        return self.client.post(ACTION_URL.format(self.record.pk), data)

    def _status_action(self, action, reason=None):
        self.client.force_login(self.officer, backend=B)
        return self.client.post(
            ACTION_URL.format(self.record.pk),
            {
                "action": action,
                "reason": reason or "Authorized status review and decision.",
            },
        )

    def test_officer_verifies_record_and_creates_audit_log(self):
        self.client.force_login(self.officer, backend=B)
        response = self._verify()

        self.assertRedirects(
            response,
            DETAIL_URL.format(self.record.pk),
            fetch_redirect_response=False,
        )
        self.record.refresh_from_db()
        self.assertTrue(self.record.government_verified)
        self.assertIsNotNone(self.record.verification_date)
        self.assertEqual(self.record.status, "active")

        log = models.OfficialLandRecordAuditLog.objects.get(record=self.record)
        self.assertEqual(log.action, "verified")
        self.assertEqual(log.performed_by_id, self.officer.pk)
        self.assertEqual(log.previous_status, "active")
        self.assertEqual(log.new_status, "active")
        self.assertEqual(log.source_reference, self.record.source_reference)

    def test_already_verified_record_does_not_create_another_log(self):
        self.client.force_login(self.officer, backend=B)
        self._verify()
        count_after_first = models.OfficialLandRecordAuditLog.objects.filter(
            record=self.record
        ).count()

        response = self._verify()

        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            models.OfficialLandRecordAuditLog.objects.filter(
                record=self.record
            ).count(),
            count_after_first,
        )

    def test_verification_requires_final_workflow_approval(self):
        workflow = self.land.government_workflow
        invalid_states = [
            ("patwari", "in_review"),
            ("kanungo", "in_review"),
            ("tehsildar", "in_review"),
            ("registrar", "in_review"),
            ("rejected", "rejected"),
            ("returned_to_citizen", "returned"),
            ("approved", "in_review"),
            ("registrar", "approved"),
        ]

        self.client.force_login(self.officer, backend=B)

        for stage, status in invalid_states:
            with self.subTest(stage=stage, status=status):
                workflow.stage = stage
                workflow.status = status
                workflow.save(update_fields=["stage", "status"])

                response = self._verify()

                self.assertEqual(response.status_code, 302)
                self.record.refresh_from_db()
                self.assertFalse(self.record.government_verified)
                self.assertIsNone(self.record.verification_date)
                self.assertFalse(
                    models.OfficialLandRecordAuditLog.objects.filter(
                        record=self.record,
                        action="verified",
                    ).exists()
                )

    def test_verification_requires_linked_workflow(self):
        self.land.government_workflow.delete()
        self.client.force_login(self.officer, backend=B)

        response = self._verify()

        self.assertEqual(response.status_code, 302)
        self.record.refresh_from_db()
        self.assertFalse(self.record.government_verified)
        self.assertIsNone(self.record.verification_date)
        self.assertFalse(
            models.OfficialLandRecordAuditLog.objects.filter(
                record=self.record,
                action="verified",
            ).exists()
        )

    def test_short_reason_is_rejected_without_verification(self):
        self.client.force_login(self.officer, backend=B)
        response = self._verify(reason="short")

        self.assertEqual(response.status_code, 302)
        self.record.refresh_from_db()
        self.assertFalse(self.record.government_verified)
        self.assertFalse(
            models.OfficialLandRecordAuditLog.objects.filter(
                record=self.record, action="verified"
            ).exists()
        )

    def test_reason_over_1000_characters_is_rejected(self):
        self.client.force_login(self.officer, backend=B)
        response = self._verify(reason="x" * 1001)

        self.assertEqual(response.status_code, 302)
        self.record.refresh_from_db()
        self.assertFalse(self.record.government_verified)

    def test_patwari_and_citizen_cannot_verify(self):
        for user in (self.patwari, self.citizen):
            with self.subTest(username=user.username):
                self.client.force_login(user, backend=B)
                response = self._verify()
                self.assertEqual(response.status_code, 403)
                self.record.refresh_from_db()
                self.assertFalse(self.record.government_verified)

    def test_officer_cannot_verify_record_outside_jurisdiction(self):
        far_land = self._land("ACTION-FAR", self.other)
        far_record = self._record(far_land, "ACTION-OLR-FAR")
        self.client.force_login(self.officer, backend=B)

        response = self.client.post(
            ACTION_URL.format(far_record.pk),
            {
                "action": "verify",
                "reason": "Checked outside assigned area.",
            },
        )

        self.assertEqual(response.status_code, 403)
        far_record.refresh_from_db()
        self.assertFalse(far_record.government_verified)
        self.assertFalse(
            models.OfficialLandRecordAuditLog.objects.filter(
                record=far_record, action="verified"
            ).exists()
        )

    def test_non_active_record_cannot_be_verified(self):
        self.record.status = "disputed"
        self.record.save(update_fields=["status"])
        self.client.force_login(self.officer, backend=B)

        response = self._verify()

        self.assertEqual(response.status_code, 302)
        self.record.refresh_from_db()
        self.assertFalse(self.record.government_verified)
        self.assertFalse(
            models.OfficialLandRecordAuditLog.objects.filter(
                record=self.record, action="verified"
            ).exists()
        )

    def test_action_rejects_get_requests(self):
        self.client.force_login(self.officer, backend=B)
        response = self.client.get(ACTION_URL.format(self.record.pk))
        self.assertEqual(response.status_code, 405)


    def test_active_record_can_be_blocked_with_audit_entry(self):
        response = self._status_action("block")

        self.assertEqual(response.status_code, 302)
        self.record.refresh_from_db()
        self.assertEqual(self.record.status, "blocked")

        log = models.OfficialLandRecordAuditLog.objects.get(
            record=self.record,
            action="status_changed",
        )
        self.assertEqual(log.previous_status, "active")
        self.assertEqual(log.new_status, "blocked")
        self.assertEqual(log.performed_by_id, self.officer.pk)
        self.assertEqual(log.source_reference, self.record.source_reference)

    def test_active_record_can_be_disputed(self):
        response = self._status_action("dispute")

        self.assertEqual(response.status_code, 302)
        self.record.refresh_from_db()
        self.assertEqual(self.record.status, "disputed")

        log = models.OfficialLandRecordAuditLog.objects.get(
            record=self.record,
            action="status_changed",
        )
        self.assertEqual(log.previous_status, "active")
        self.assertEqual(log.new_status, "disputed")

    def test_blocked_record_can_be_disputed_then_reactivated(self):
        self.record.status = "blocked"
        self.record.save(update_fields=["status"])

        first_response = self._status_action("dispute")
        self.assertEqual(first_response.status_code, 302)

        self.record.refresh_from_db()
        self.assertEqual(self.record.status, "disputed")

        second_response = self._status_action("activate")
        self.assertEqual(second_response.status_code, 302)

        self.record.refresh_from_db()
        self.assertEqual(self.record.status, "active")

        logs = models.OfficialLandRecordAuditLog.objects.filter(
            record=self.record,
            action="status_changed",
        ).order_by("created_at", "pk")

        self.assertEqual(logs.count(), 2)
        self.assertEqual(
            list(logs.values_list("previous_status", "new_status")),
            [("blocked", "disputed"), ("disputed", "active")],
        )

    def test_blocked_record_can_be_reactivated_directly(self):
        self.record.status = "blocked"
        self.record.save(update_fields=["status"])

        response = self._status_action("activate")

        self.assertEqual(response.status_code, 302)
        self.record.refresh_from_db()
        self.assertEqual(self.record.status, "active")

    def test_transferred_record_cannot_be_changed_manually(self):
        self.record.status = "transferred"
        self.record.save(update_fields=["status"])

        response = self._status_action("activate")

        self.assertEqual(response.status_code, 302)
        self.record.refresh_from_db()
        self.assertEqual(self.record.status, "transferred")
        self.assertFalse(
            models.OfficialLandRecordAuditLog.objects.filter(
                record=self.record,
                action="status_changed",
            ).exists()
        )

    def test_status_change_requires_valid_reason(self):
        response = self._status_action("block", reason="short")

        self.assertEqual(response.status_code, 302)
        self.record.refresh_from_db()
        self.assertEqual(self.record.status, "active")
        self.assertFalse(
            models.OfficialLandRecordAuditLog.objects.filter(
                record=self.record,
                action="status_changed",
            ).exists()
        )

    def test_detail_page_displays_audit_history(self):
        models.OfficialLandRecordAuditLog.objects.create(
            record=self.record,
            action="created",
            performed_by=self.officer,
            reason="Official record entered from register.",
            previous_status="",
            new_status="active",
            source_reference=self.record.source_reference,
        )
        self.client.force_login(self.officer, backend=B)

        response = self.client.get(DETAIL_URL.format(self.record.pk))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Official Record Audit History")
        self.assertContains(response, "Official record entered from register.")
        self.assertContains(response, "Verify Official Record")

    def test_audit_log_can_be_created(self):
        log = models.OfficialLandRecordAuditLog.objects.create(
            record=self.record,
            action="created",
            performed_by=self.officer,
            reason="Initial official record registration.",
            new_status="active",
            source_reference=self.record.source_reference,
        )

        self.assertIsNotNone(log.pk)
        self.assertTrue(
            models.OfficialLandRecordAuditLog.objects.filter(
                pk=log.pk
            ).exists()
        )

    def test_existing_audit_log_cannot_be_modified(self):
        log = models.OfficialLandRecordAuditLog.objects.create(
            record=self.record,
            action="created",
            performed_by=self.officer,
            reason="Original audit entry.",
            new_status="active",
        )

        log.reason = "Attempted unauthorized modification."

        with self.assertRaisesMessage(
            ValueError,
            "OfficialLandRecordAuditLog entries are immutable.",
        ):
            log.save()

        log.refresh_from_db()
        self.assertEqual(log.reason, "Original audit entry.")

    def test_existing_audit_log_cannot_be_deleted(self):
        log = models.OfficialLandRecordAuditLog.objects.create(
            record=self.record,
            action="created",
            performed_by=self.officer,
            reason="Audit entry must be preserved.",
            new_status="active",
        )

        with self.assertRaisesMessage(
            ValueError,
            "OfficialLandRecordAuditLog entries cannot be deleted.",
        ):
            log.delete()

        self.assertTrue(
            models.OfficialLandRecordAuditLog.objects.filter(
                pk=log.pk
            ).exists()
        )
