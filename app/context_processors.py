from app.mortgage import is_bank_officer

def government_roles(request):
    user = request.user

    government_roles = {
        "Patwari",
        "Kanungo",
        "Tehsildar",
        "Government Officer",
        "Land Registrar",
        "Fard Officer",
        "Auditor",
    }

    if not user.is_authenticated:
        role_names = set()
        is_admin = False
    else:
        role_names = set(user.groups.values_list("name", flat=True))
        is_admin = user.is_superuser

    bank_access = is_bank_officer(user) if user.is_authenticated else False

    if is_admin:
        government_role = "Administrator"
    else:
        role_priority = [
            "Patwari",
            "Kanungo",
            "Tehsildar",
            "Government Officer",
            "Land Registrar",
            "Fard Officer",
            "Auditor",
        ]
        government_role = next(
            (role for role in role_priority if role in role_names),
            "",
        )

    return {
        "is_government_user": is_admin or bool(role_names.intersection(government_roles)),
        "is_government_officer": is_admin or "Government Officer" in role_names,
        "is_patwari": is_admin or "Patwari" in role_names or "Government Officer" in role_names,
        "is_kanungo": is_admin or "Kanungo" in role_names,
        "is_tehsildar": is_admin or "Tehsildar" in role_names,
        "is_land_registrar": is_admin or "Land Registrar" in role_names,
        "is_fard_officer": is_admin or "Fard Officer" in role_names,
        "is_auditor": is_admin or "Auditor" in role_names,
        "is_bank_officer": bank_access,
        "is_fbr_officer": is_admin or "FBR Officer" in role_names,
        "is_judge": is_admin or "Judge" in role_names,
        "government_role": government_role,
        "government_role_label": government_role,
    }
