from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from app import models

DISTRICT_ID = 53
TEHSILS = ["Rawalpindi Saddar", "Potohar", "Gujar Khan"]
STAGES = ["patwari", "kanungo", "tehsildar", "registrar"]
SURVEY = "DEMO-RWP-%03d"


class Command(BaseCommand):
    help = "Create demo official records and workflow cases (Rawalpindi)."

    def add_arguments(self, parser):
        parser.add_argument("--reset", action="store_true",
                            help="Delete demo records and workflow cases")

    def handle(self, *args, **opts):
        if opts["reset"]:
            self.reset()
            return
        district = models.AdministrativeArea.objects.filter(
            pk=DISTRICT_ID).first()
        if not district:
            raise CommandError("Rawalpindi district (id 53) not found.")
        with transaction.atomic():
            tehsils = self.make_tehsils(district)
            self.make_records(tehsils)
            self.make_workflows(tehsils)
        self.stdout.write(self.style.SUCCESS("Government demo data ready."))

    def reset(self):
        lands = models.Land.objects.filter(survey_no__startswith="DEMO-RWP")
        a = models.GovernmentWorkflowCase.objects.filter(
            land__in=lands).delete()
        b = models.OfficialLandRecord.objects.filter(
            land__in=lands).delete()
        self.stdout.write("Reset: %s %s" % (a, b))

    def make_tehsils(self, district):
        out = []
        for name in TEHSILS:
            area, _ = models.AdministrativeArea.objects.get_or_create(
                name=name, parent=district,
                defaults={"area_type": "tehsil", "is_active": True,
                          "code": "DEMO-" + name.replace(" ", "-").upper()})
            out.append(area)
        return out

    def make_records(self, tehsils):
        for i in range(1, 13):
            land = models.Land.objects.filter(survey_no=SURVEY % i).first()
            if not land or hasattr(land, "official_record"):
                continue
            verified = i <= 8
            models.OfficialLandRecord.objects.create(
                land=land,
                administrative_area=tehsils[i % len(tehsils)],
                official_record_no="DEMO-OLR-%05d" % i,
                khasra_no="K-%d" % (100 + i),
                khata_no="KH-%d" % (10 + i),
                mouza=land.area_name or "Rawalpindi",
                tehsil=tehsils[i % len(tehsils)].name,
                district="Rawalpindi", province="Punjab",
                land_type=land.get_property_type_display(),
                status="active",
                government_verified=verified,
                verification_date=timezone.now() if verified else None,
                remarks="Demo record",
            )

    def make_workflows(self, tehsils):
        for n, i in enumerate(range(13, 17)):
            land = models.Land.objects.filter(survey_no=SURVEY % i).first()
            if not land or hasattr(land, "government_workflow"):
                continue
            models.GovernmentWorkflowCase.objects.create(
                land=land,
                administrative_area=tehsils[n % len(tehsils)],
                administrative_area_confirmed=True,
                application_no="DEMO-GLR-%03d" % i,
                stage=STAGES[n], status="in_review",
                submitted_by=land.user,
                citizen_remarks="Demo application",
            )
