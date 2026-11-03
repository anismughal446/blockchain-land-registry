from datetime import date
from decimal import Decimal

from django.core.management.base import BaseCommand

from app.models import ValuationRate, TaxRateConfig


# DEMO PLACEHOLDER RATES ONLY. These are NOT official FBR/DC rates.
# Replace them with the current official valuation table before any real use.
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
    help = "Load demo valuation rates and tax config (placeholders, not official)."

    def handle(self, *args, **options):
        today = date.today()
        created = 0

        for area, ptype, rate in DEMO_RATES:
            _, was_created = ValuationRate.objects.get_or_create(
                city="Rawalpindi",
                area_name=area,
                property_type=ptype,
                effective_from=date(today.year, 1, 1),
                defaults={"rate_per_marla": Decimal(rate), "is_active": True},
            )
            created += int(was_created)

        TaxRateConfig.objects.get_or_create(
            name="Demo rates",
            effective_from=date(today.year, 1, 1),
            defaults={
                "stamp_duty_pct": Decimal("1.00"),
                "cvt_pct": Decimal("2.00"),
                "seller_advance_tax_pct": Decimal("3.00"),
                "buyer_advance_tax_pct": Decimal("2.00"),
                "registration_fee_pct": Decimal("1.00"),
                "is_active": True,
            },
        )

        self.stdout.write(self.style.SUCCESS(
            f"Demo data ready: {created} new valuation rates."
        ))
