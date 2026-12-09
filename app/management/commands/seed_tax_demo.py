from datetime import date
from decimal import Decimal

from django.core.management.base import BaseCommand

from app.models import ValuationRate, TaxRateConfig

# DEMO PLACEHOLDER RATES ONLY. Not official FBR/DC rates.
DEMO_RATES = [
    ("Saddar", "residential", "6500000"),
    ("Saddar", "commercial", "12000000"),
    ("Chaklala Scheme III", "residential", "4500000"),
    ("Chaklala Scheme III", "commercial", "9000000"),
    ("Bahria Town Phase 4", "residential", "5500000"),
    ("Bahria Town Phase 4", "commercial", "10000000"),
    ("Satellite Town", "residential", "5000000"),
    ("Westridge", "residential", "3500000"),
    ("Adiala Road", "residential", "1500000"),
    ("Adiala Road", "agricultural", "800000"),
]


class Command(BaseCommand):
    help = "Load demo valuation rates and tax config (placeholders)."

    def handle(self, *args, **options):
        start = date(date.today().year, 1, 1)
        created = 0
        for area, ptype, rate in DEMO_RATES:
            _, new = ValuationRate.objects.get_or_create(
                city="Rawalpindi",
                area_name=area,
                property_type=ptype,
                effective_from=start,
                defaults={"rate_per_marla": Decimal(rate)},
            )
            created += int(new)
        TaxRateConfig.objects.get_or_create(
            name="Demo rates", effective_from=start
        )
        self.stdout.write(self.style.SUCCESS(f"{created} new rates."))
