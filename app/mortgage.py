from app import models


def active_mortgage(land):
    return models.Mortgage.objects.filter(land=land, status="active").first()


def bank_name_for_user(user):
    """Return the user's active bank affiliation, or None."""
    if not user.is_authenticated or not user.is_active:
        return None

    assignment = (
        models.BankOfficerAssignment.objects
        .filter(user=user, is_active=True)
        .values_list("bank_name", flat=True)
        .first()
    )
    return assignment


def is_bank_officer(user):
    """Superusers retain admin access; bank staff need an active assignment."""
    if not user.is_authenticated or not user.is_active:
        return False

    if user.is_superuser:
        return True

    if not user.groups.filter(name="Bank Officer").exists():
        return False

    return bool(bank_name_for_user(user))
