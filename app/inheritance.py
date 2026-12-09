"""Basic Hanafi inheritance share calculator (DEMO, basic cases only).

Not legal advice. Anything outside the supported heirs raises
ManualReview instead of guessing.
"""
from fractions import Fraction as F


class ManualReview(Exception):
    """Case is outside the supported basic scenarios."""


def calculate(husband=False, wives=0, sons=0, daughters=0,
              father=False, mother=False, siblings=False):
    if min(wives, sons, daughters) < 0 or wives > 4:
        raise ValueError("Invalid heir counts.")
    if husband and wives:
        raise ValueError("Deceased cannot have both husband and wives.")
    if siblings:
        raise ManualReview("Siblings affect the mother's share; manual review.")
    if not (husband or wives or sons or daughters or father or mother):
        raise ManualReview("No heirs entered.")

    children = sons + daughters > 0
    s = {}
    if husband:
        s["husband"] = F(1, 4) if children else F(1, 2)
    if wives:
        s["wives"] = F(1, 8) if children else F(1, 4)
    spouse = sum(s.values(), F(0))
    if mother:
        if children:
            s["mother"] = F(1, 6)
        elif father and spouse:
            s["mother"] = (1 - spouse) / 3
        else:
            s["mother"] = F(1, 3)
    if father and children:
        s["father"] = F(1, 6)
    if daughters and not sons:
        s["daughters"] = F(1, 2) if daughters == 1 else F(2, 3)

    fixed = sum(s.values(), F(0))
    if fixed > 1:                                  # awl
        s = {k: v / fixed for k, v in s.items()}
    else:
        residue = 1 - fixed
        if residue > 0:
            if sons:                               # sons take residue 2:1
                units = 2 * sons + daughters
                s["sons"] = residue * 2 * sons / units
                if daughters:
                    s["daughters"] = residue * daughters / units
            elif father:
                s["father"] = s.get("father", F(0)) + residue
            else:                                  # radd (never to spouses)
                eligible = {k: v for k, v in s.items()
                            if k not in ("husband", "wives")}
                if not eligible:
                    raise ManualReview("No eligible heirs for the remainder.")
                total = sum(eligible.values(), F(0))
                for k, v in eligible.items():
                    s[k] = v + residue * v / total

    counts = {"husband": 1, "wives": wives, "sons": sons,
              "daughters": daughters, "father": 1, "mother": 1}
    rows = [{"heir": k, "count": counts[k], "share": v,
             "per_head": v / counts[k]} for k, v in s.items()]
    assert sum(r["share"] for r in rows) == 1
    return rows


def amounts(rows, estate_value):
    return [dict(r, amount=r["share"] * estate_value,
                 per_head_amount=r["per_head"] * estate_value) for r in rows]
