from decimal import Decimal, InvalidOperation
from fractions import Fraction

from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from app import inheritance

LABELS = {
    "husband": "Husband", "wives": "Wife / Wives", "sons": "Son(s)",
    "daughters": "Daughter(s)", "father": "Father", "mother": "Mother",
}


def _count(value):
    try:
        n = int((value or "").strip() or 0)
    except ValueError:
        raise ValueError("Counts must be whole numbers.")
    if n < 0 or n > 50:
        raise ValueError("Counts must be between 0 and 50.")
    return n


@login_required
def inheritance_calculator(request):
    ctx = {"form": request.POST}
    if request.method == "POST":
        p = request.POST
        try:
            estate = Decimal((p.get("estate") or "0").strip() or "0")
            if not estate.is_finite() or estate < 0:
                raise ValueError("Estate value must be a positive number.")
            rows = inheritance.calculate(
                husband=p.get("husband") == "on",
                wives=_count(p.get("wives")),
                sons=_count(p.get("sons")),
                daughters=_count(p.get("daughters")),
                father=p.get("father") == "on",
                mother=p.get("mother") == "on",
                siblings=p.get("siblings") == "on",
            )
            rows = inheritance.amounts(rows, Fraction(estate))
            for r in rows:
                r["label"] = LABELS[r["heir"]]
                r["fraction"] = "%d/%d" % (
                    r["share"].numerator, r["share"].denominator)
                r["percent"] = round(float(r["share"]) * 100, 2)
                r["amount_pkr"] = round(r["amount"])
                r["per_head_pkr"] = round(r["per_head_amount"])
            ctx["rows"] = rows
        except inheritance.ManualReview as e:
            ctx["manual"] = str(e)
        except (ValueError, InvalidOperation, ArithmeticError) as e:
            ctx["error"] = str(e) or "Invalid input."
    return render(request, "user/inheritance.html", ctx)
