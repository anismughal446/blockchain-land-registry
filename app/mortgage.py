from app import models


def active_mortgage(land):
    return models.Mortgage.objects.filter(land=land, status="active").first()


def is_bank_officer(user):
    if not user.is_authenticated:
        return False
    return user.is_superuser or user.groups.filter(name="Bank Officer").exists()
