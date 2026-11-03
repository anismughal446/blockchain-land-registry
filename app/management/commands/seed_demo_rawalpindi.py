from decimal import Decimal

from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from app import models, tax

PREFIX = "demo_"
SQFT_PER_MARLA = Decimal("272.25")
PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
CITIZENS = ["demo_citizen1", "demo_citizen2", "demo_citizen3"]
STAFF = {
    "demo_patwari": "Patwari",
    "demo_fard": "Fard Officer",
    "demo_auditor": "Auditor",
}
AREAS = [
    ("Saddar", "residential"), ("Saddar", "commercial"),
    ("Chaklala Scheme III", "residential"),
    ("Chaklala Scheme III", "commercial"),
    ("Bahria Town Phase 4", "residential"),
    ("Bahria Town Phase 4", "commercial"),
    ("Satellite Town", "residential"), ("Westridge", "residential"),
    ("Adiala Road", "residential"), ("Adiala Road", "agricultural"),
]
MARLAS = [5, 10, 7, 20, 3]


class Command(BaseCommand):
    help = "Create demo users, Rawalpindi properties, offers and transfers."

    def add_arguments(self, parser):
        parser.add_argument("--password", help="Password for demo users")
        parser.add_argument("--reset", action="store_true",
                            help="Delete all demo_ users and their lands")

    def handle(self, *args, **opts):
        if opts["reset"]:
            result = models.User.objects.filter(
                username__startswith=PREFIX).delete()
            self.stdout.write(f"Reset done: {result}")
            return
        if not opts["password"]:
            raise CommandError("Pass --password YOURPASSWORD")
        if not tax.get_active_tax_config():
            raise CommandError("Run seed_tax_demo first.")
        with transaction.atomic():
            users = self.make_users(opts["password"])
            citizens = [users[u] for u in CITIZENS]
            lands = self.make_lands(citizens)
            self.make_offers(lands, citizens)
            self.make_transfers(lands, citizens)
            self.assign_staff(users)
        self.stdout.write(self.style.SUCCESS("Demo data ready."))

    def make_users(self, password):
        users = {}
        for i, name in enumerate(CITIZENS + list(STAFF), start=1):
            u, new = models.User.objects.get_or_create(
                username=name,
                defaults={
                    "cnic": f"3740{i:09d}",
                    "wallet": f"0xDEMO{i:036d}",
                    "first_name": name.replace("demo_", "").title(),
                },
            )
            if new:
                u.set_password(password)
                u.save()
            users[name] = u
        return users

    def make_lands(self, citizens):
        lands = []
        for i in range(20):
            area_name, ptype = AREAS[i % len(AREAS)]
            marla = MARLAS[i % len(MARLAS)]
            survey = f"DEMO-RWP-{i + 1:03d}"
            land = models.Land.objects.filter(survey_no=survey).first()
            if not land:
                fbr, _ = tax.lookup_fbr_value(area_name, marla, ptype)
                land = models.Land(
                    user=citizens[i % 3],
                    area=int(Decimal(marla) * SQFT_PER_MARLA),
                    address=f"Plot {i + 1}, {area_name}, Rawalpindi",
                    price=int(fbr * Decimal("1.05")) or 1,
                    survey_no=survey, verfy=True, for_sell=True,
                    area_name=area_name, property_type=ptype,
                )
                land.document.save(
                    f"{survey}.pdf", ContentFile(PDF), save=False)
                land.save()
            lands.append(land)
        return lands

    def make_offers(self, lands, citizens):
        for i, land in enumerate(lands[:8]):
            if models.Request.objects.filter(land=land).exists():
                continue
            buyer = next(c for c in citizens if c.pk != land.user_id)
            marla = Decimal(land.area) / SQFT_PER_MARLA
            fbr = tax.lookup_fbr_value(
                land.area_name, marla, land.property_type)[0]
            factor = Decimal("0.60") if i < 4 else Decimal("1.05")
            req = models.Request.objects.create(
                sender=buyer, land=land, amount=int(fbr * factor) or 1)
            tax.assess_request(req)

    def make_transfers(self, lands, citizens):
        a, b, c = citizens
        for idx in (16, 17):
            land = lands[idx]
            if models.LandTransferHistory.objects.filter(land=land).exists():
                continue
            for step, (old, new) in enumerate([(a, b), (b, c)], start=1):
                models.LandTransferHistory.objects.create(
                    land=land, previous_owner=old, new_owner=new,
                    transaction_hash=f"0xDEMO{land.pk:04d}{step:060d}",
                    contract_address="0xDEMO" + "0" * 36,
                )
            land.user = c
            land.save(update_fields=["user"])

    def assign_staff(self, users):
        area = (models.AdministrativeArea.objects
                .filter(is_active=True).exclude(area_type="country").first())
        if not area:
            self.stdout.write("No AdministrativeArea found: staff skipped.")
            return
        for name, role in STAFF.items():
            models.GovernmentStaffAssignment.objects.get_or_create(
                user=users[name], administrative_area=area, role=role)
        self.stdout.write(f"Staff assigned in area: {area}")
