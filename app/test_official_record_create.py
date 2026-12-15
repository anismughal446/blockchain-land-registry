from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase

from app import models

B = "django.contrib.auth.backends.ModelBackend"
URL = "/government/official-land-record/add/"


class OfficialRecordCreateTests(TestCase):
    def setUp(self):
        self.area = models.AdministrativeArea.objects.create(
            name="T-Area", area_type="district", is_active=True, code="TA1")
        self.other = models.AdministrativeArea.objects.create(
            name="T-Other", area_type="district", is_active=True, code="TA2")
        self.citizen = self._user("t_citizen", "11")
        self.officer = self._staff("t_officer", "Government Officer", "22", self.area)
        self.patwari = self._staff("t_patwari", "Patwari", "33", self.area)
        self.land = self._land("L-1", self.area)
        self.far_land = self._land("L-2", self.other)

    def _user(self, name, n):
        return models.User.objects.create_user(
            username=name, password="x", wallet="w" + n, cnic=n * 7)

    def _staff(self, name, role, n, area):
        u = self._user(name, n)
        u.groups.add(Group.objects.get_or_create(name=role)[0])
        models.GovernmentStaffAssignment.objects.create(
            user=u, administrative_area=area, role=role)
        return u

    def _land(self, survey, area):
        land = models.Land.objects.create(
            user=self.citizen, area=1, address="A " + survey, price=1,
            survey_no=survey, verfy=True,
            document=SimpleUploadedFile("d.txt", b"x"))
        models.GovernmentWorkflowCase.objects.create(
            land=land, administrative_area=area,
            administrative_area_confirmed=True, application_no="APP-" + survey,
            stage="approved", status="approved", submitted_by=self.citizen)
        return land

    def _data(self, land, **extra):
        d = {"land": land.pk, "official_record_no": "OLR-" + land.survey_no,
             "source_reference": "Register 5", "reason": "Verified from register.",
             "status": "blocked", "government_verified": "on",
             "administrative_area": self.other.pk}
        d.update(extra)
        return d

    def test_officer_creates_record_and_server_sets_fields(self):
        self.client.force_login(self.officer, backend=B)
        r = self.client.post(URL, self._data(self.land))
        self.assertEqual(r.status_code, 302)
        rec = models.OfficialLandRecord.objects.get(land=self.land)
        self.assertEqual(rec.administrative_area_id, self.area.pk)
        self.assertEqual(rec.status, "active")
        self.assertFalse(rec.government_verified)
        log = models.OfficialLandRecordAuditLog.objects.get(record=rec)
        self.assertEqual(log.action, "created")
        self.assertEqual(log.performed_by_id, self.officer.pk)

    def test_land_outside_jurisdiction_is_rejected(self):
        self.client.force_login(self.officer, backend=B)
        r = self.client.post(URL, self._data(self.far_land))
        self.assertEqual(r.status_code, 200)
        self.assertFalse(models.OfficialLandRecord.objects.filter(
            land=self.far_land).exists())

    def test_patwari_and_citizen_cannot_create(self):
        for u in (self.patwari, self.citizen):
            self.client.force_login(u, backend=B)
            r = self.client.post(URL, self._data(self.land))
            self.assertIn(r.status_code, (302, 403))
            self.assertFalse(models.OfficialLandRecord.objects.filter(
                land=self.land).exists())

    def test_duplicate_record_is_rejected(self):
        self.client.force_login(self.officer, backend=B)
        self.client.post(URL, self._data(self.land))
        r = self.client.post(URL, self._data(self.land, official_record_no="OLR-2"))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(models.OfficialLandRecord.objects.filter(
            land=self.land).count(), 1)

    def test_short_reason_is_rejected(self):
        self.client.force_login(self.officer, backend=B)
        r = self.client.post(URL, self._data(self.land, reason="short"))
        self.assertEqual(r.status_code, 200)
        self.assertFalse(models.OfficialLandRecord.objects.filter(
            land=self.land).exists())

    def test_registration_rejected_before_final_approval(self):
        workflow = self.land.government_workflow
        self.client.force_login(self.officer, backend=B)

        for stage in ("patwari", "kanungo", "tehsildar", "registrar"):
            workflow.stage = stage
            workflow.status = "in_review"
            workflow.save()

            response = self.client.post(URL, self._data(self.land))

            self.assertEqual(response.status_code, 200, stage)
            self.assertFalse(
                models.OfficialLandRecord.objects.filter(
                    land=self.land
                ).exists(),
                stage,
            )

    def test_registration_rejected_for_rejected_application(self):
        workflow = self.land.government_workflow
        workflow.stage = "rejected"
        workflow.status = "rejected"
        workflow.save()

        self.client.force_login(self.officer, backend=B)
        response = self.client.post(URL, self._data(self.land))

        self.assertEqual(response.status_code, 200)
        self.assertFalse(
            models.OfficialLandRecord.objects.filter(land=self.land).exists()
        )

    def test_registration_rejected_for_returned_application(self):
        workflow = self.land.government_workflow
        workflow.stage = "returned_to_citizen"
        workflow.status = "returned"
        workflow.save()

        self.client.force_login(self.officer, backend=B)
        response = self.client.post(URL, self._data(self.land))

        self.assertEqual(response.status_code, 200)
        self.assertFalse(
            models.OfficialLandRecord.objects.filter(land=self.land).exists()
        )

    def test_registration_requires_both_approved_stage_and_status(self):
        workflow = self.land.government_workflow
        self.client.force_login(self.officer, backend=B)

        invalid_states = (
            ("approved", "in_review"),
            ("registrar", "approved"),
        )

        for stage, status in invalid_states:
            workflow.stage = stage
            workflow.status = status
            workflow.save()

            response = self.client.post(URL, self._data(self.land))

            self.assertEqual(response.status_code, 200)
            self.assertFalse(
                models.OfficialLandRecord.objects.filter(
                    land=self.land
                ).exists()
            )

    def test_form_dropdown_excludes_unapproved_applications(self):
        workflow = self.land.government_workflow
        self.client.force_login(self.officer, backend=B)

        workflow.stage = "registrar"
        workflow.status = "in_review"
        workflow.save()

        response = self.client.get(URL)

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(
            response,
            f'<option value="{self.land.pk}"',
            html=False,
        )
