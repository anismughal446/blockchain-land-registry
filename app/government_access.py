"""
Shared jurisdiction checks for government land-record views.

Rules:
- Superusers retain unrestricted access.
- Other users need both the relevant government group and an active
  GovernmentStaffAssignment for the relevant administrative area.
- Assignments cover the assigned active area and its active descendants.
- Missing area mappings fail closed.
- This module does not change records or perform blockchain transactions.
"""

from app import models


GOVERNMENT_ROLES = (
    "Patwari",
    "Kanungo",
    "Tehsildar",
    "Government Officer",
    "Land Registrar",
    "Inspector",
    "Fard Officer",
    "Auditor",
    "Judge",
)


def _authorized_group_roles(user, roles=None):
    """Return requested roles the authenticated user actually belongs to."""
    if not getattr(user, "is_authenticated", False):
        return set()

    requested_roles = set(roles or GOVERNMENT_ROLES)
    requested_roles.intersection_update(GOVERNMENT_ROLES)

    return set(
        user.groups.filter(name__in=requested_roles)
        .values_list("name", flat=True)
    )


def area_ids_for_user(user, roles=None):
    """
    Return the user's authorized active area IDs.

    Returns:
        None: superuser; unrestricted.
        set(): no valid role/area assignment; no jurisdiction access.
        set of IDs: assigned areas and active descendants.
    """
    if not getattr(user, "is_authenticated", False):
        return set()

    if user.is_superuser:
        return None

    authorized_roles = _authorized_group_roles(user, roles=roles)
    if not authorized_roles:
        return set()

    assignments = models.GovernmentStaffAssignment.objects.filter(
        user=user,
        role__in=authorized_roles,
        is_active=True,
        administrative_area__is_active=True,
    ).values_list("administrative_area_id", flat=True)

    allowed_ids = set(assignments)
    if not allowed_ids:
        return set()

    # Walk down the hierarchy. The seen set prevents loops if the
    # administrative hierarchy contains accidental cycles.
    frontier = set(allowed_ids)

    while frontier:
        child_ids = set(
            models.AdministrativeArea.objects.filter(
                parent_id__in=frontier,
                is_active=True,
            ).values_list("id", flat=True)
        )
        new_ids = child_ids - allowed_ids
        if not new_ids:
            break

        allowed_ids.update(new_ids)
        frontier = new_ids

    return allowed_ids


def has_area_access(user, area_id, roles=None):
    """Check role membership and jurisdiction for one area."""
    if not getattr(user, "is_authenticated", False):
        return False

    if user.is_superuser:
        return True

    if not area_id:
        return False

    allowed_ids = area_ids_for_user(user, roles=roles)
    return area_id in allowed_ids


def scope_queryset_by_area(queryset, user, area_lookup, roles=None):
    """
    Restrict a queryset by an area-ID lookup.

    Example:
        scope_queryset_by_area(
            OfficialLandRecord.objects.all(),
            user,
            "administrative_area_id",
            roles=("Land Registrar",),
        )

    Superusers receive the original queryset. Users without valid
    assignments receive an empty queryset.
    """
    if not getattr(user, "is_authenticated", False):
        return queryset.none()

    if user.is_superuser:
        return queryset

    allowed_ids = area_ids_for_user(user, roles=roles)
    if not allowed_ids:
        return queryset.none()

    return queryset.filter(**{
        "%s__in" % area_lookup: allowed_ids
    })


def land_area_id(land_id):
    """
    Return the linked OfficialLandRecord area ID.

    Do not infer jurisdiction from free-text address fields.
    Missing official records or missing area mappings return None.
    """
    if not land_id:
        return None

    return (
        models.OfficialLandRecord.objects.filter(land_id=land_id)
        .values_list("administrative_area_id", flat=True)
        .first()
    )


def has_land_area_access(user, land_id, roles=None):
    """Check access to a land record through its official area mapping."""
    if not getattr(user, "is_authenticated", False):
        return False

    if user.is_superuser:
        return True

    area_id = land_area_id(land_id)
    if area_id is None:
        return False

    return has_area_access(user, area_id, roles=roles)


def scope_land_related_queryset(queryset, user, land_lookup, roles=None):
    """
    Scope records whose jurisdiction comes from a linked Land's
    OfficialLandRecord, e.g. workflow cases, Fard requests, and Fards.

    land_lookup is the ORM path to the Land foreign key, such as "land"
    or "request__land".
    """
    if not getattr(user, "is_authenticated", False):
        return queryset.none()

    if user.is_superuser:
        return queryset

    allowed_ids = area_ids_for_user(user, roles=roles)
    if not allowed_ids:
        return queryset.none()

    area_lookup = (
        "%s__official_record__administrative_area_id__in" % land_lookup
    )
    return queryset.filter(**{
        area_lookup: allowed_ids
    })


def has_workflow_area_access(user, workflow, roles=None):
    """
    Check jurisdiction using the workflow's explicit administrative area.

    A missing workflow area fails closed for ordinary government users.
    Superuser access follows the existing project policy.
    """
    if not getattr(user, "is_authenticated", False):
        return False

    if user.is_superuser:
        return True

    if workflow is None:
        return False

    area_id = getattr(workflow, "administrative_area_id", None)
    if not area_id:
        return False

    return has_area_access(user, area_id, roles=roles)


def scope_workflow_queryset_by_area(queryset, user, roles=None):
    """
    Restrict GovernmentWorkflowCase records by their own area assignment.

    This deliberately does not depend on Land.official_record, because a
    workflow must be reviewable before an official record exists.
    """
    return scope_queryset_by_area(
        queryset,
        user,
        "administrative_area_id",
        roles=roles,
    )
