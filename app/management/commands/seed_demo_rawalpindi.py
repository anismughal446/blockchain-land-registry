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
    ("Chaklala Scheme III", "residential"), ("Chaklala Scheme III", "commercial"),
    ("Bahria Town Phase 4", "residential"), ("Bahria Town Phase 4", "commercial"),
    ("Satellite Town", "residential"), ("Westridge", "residential"),
    ("Adiala Road", "residential"), ("Adiala Road", "agricultural"),
]
MARLAS = [5, 10, 7, 20, 3]


class Command(BaseCommand):
    help = "Create demo users, Rawalpindi properties, offers and transfers."

    def add_arguments(self, parser):
        parser.add_argument("--password", help="Password for all demo users")
        parser.add_argument("--reset", action="store_true",
                            help="Delete all demo_ users (and their lands)")

    def handle(self, *args, **opts):
        if opts["reset"]:
            n = models.User.objects.filter(username__startswith=PREFIX).delete()
            self.stdout.write(f"Reset done: {n}")
            return
        if not opts["password"]:
            raise CommandError("Pass --password YOURPASSWORD")
        if not tax.get_active_tax_config():
python manage.py seed_demo_rawalpindi --password YOURPASSWORD
python manage.py shell << 'PYEOF'
from app import models
print("demo users:", models.User.objects.filter(username__startswith="demo_").count())
print("demo lands:", models.Land.objects.filter(survey_no__startswith="DEMO-RWP").count())
print("offers:", models.Request.objects.filter(land__survey_no__startswith="DEMO-RWP").count())
print("undervalued:", models.TaxAssessment.objects.filter(land__survey_no__startswith="DEMO-RWP", undervalued=True).count())
print("transfers:", models.LandTransferHistory.objects.filter(land__survey_no__startswith="DEMO-RWP").count())
