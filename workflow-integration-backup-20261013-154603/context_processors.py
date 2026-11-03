def government_roles(request):
    user = request.user

    if not user.is_authenticated:
        return {
            "is_government_user": False,
            "is_government_officer": False,
            "is_land_registrar": False,
            "is_fard_officer": False,
            "is_auditor": False,
            "government_role": "",
            "government_role_label": "",
        }

    if user.is_superuser:
        return {
            "is_government_user": True,
            "is_government_officer": True,
            "is_land_registrar": True,
            "is_fard_officer": True,
            "is_auditor": True,
            "government_role": "Administrator",
            "government_role_label": "Administrator",
        }

    role_names = set(
        user.groups.values_list("name", flat=True)
    )

    role_priority = [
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
        "is_government_user": bool(
            role_names.intersection({
                "Government Officer",
                "Land Registrar",
                "Fard Officer",
                "Auditor",
            })
        ),
        "is_government_officer": "Government Officer" in role_names,
        "is_land_registrar": "Land Registrar" in role_names,
        "is_fard_officer": "Fard Officer" in role_names,
        "is_auditor": "Auditor" in role_names,
        "government_role": government_role,
        "government_role_label": government_role,
    }
