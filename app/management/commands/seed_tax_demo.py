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
    help = "Load demo valuation rates and tax config (placeholders, not officiapython manage.py seed_tax_demoement/commands/seed_tax_demo.py && echo "OK"ue},
OK
Demo data ready: 10 new valuation rates.
(venv38) anees@anees-ThinkPad-T460s:~/BlockChainApp-original/BlockChainApp-working$ python manage.py shell << 'PYEOF'
from decimal import Decimal
from app import tax

cfg = tax.get_active_tax_config()
fbr_value, rate = tax.lookup_fbr_value("Saddar", 5, "residential")
print("Config:", cfg)
print("FBR value (5 marla Saddar):", fbr_value)

result = tax.calculate_property_tax(Decimal("20000000"), fbr_value, cfg)
for k, v in result.items():
    print(f"{k:22} {v}")
