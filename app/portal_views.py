from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin
from django.core.exceptions import PermissionDenied
from django.views.generic import TemplateView

from app.government_access import area_ids_for_user
from app.mortgage import is_bank_officer

GOVERNMENT_ONLY_ROLES = frozenset({
    "Patwari", "Kanungo", "Tehsildar", "Government Officer",
    "Land Registrar", "Inspector", "Fard Officer", "Auditor",
    "Judge", "Bank Officer", "FBR Officer",
})


PORTALS = {
    "citizen": {
        "title": "Citizen Portal",
        "role": None,
        "description": "Manage your own land information, submit requests, and follow your applications.",
        "links": [
            ("Citizen Dashboard", "/user/dashboard/"),
            ("My Land", "/user/my-land/"),
            ("Add Land", "/user/add-user-land/"),
            ("Land Gallery", "/user/land-gellery/"),
            ("Submit Government Workflow", "/user/submit-government-workflow/"),
            ("Request Fard", "/user/request-fard/"),
            ("Sent Requests", "/user/sent-request/"),
            ("Received Requests", "/user/received-request/"),
            ("Tax & Fees", "/user/tax-assessments/"),
            ("Identity Verification", "/user/identity-verification/"),
            ("Inheritance Calculator", "/user/inheritance/"),
        ],
    },
    "patwari": {
        "title": "Patwari Portal",
        "role": "Patwari",
        "description": "Start and process assigned land-record workflows within your authorized jurisdiction.",
        "links": [
            ("Government Workflows", "/government/workflows/"),
            ("Government Land Records", "/government/land-records/"),
            ("Government Land Parcels", "/government/land-parcels/"),
            ("Map Corrections", "/government/map-corrections/"),
        ],
    },
    "kanungo": {
        "title": "Kanungo Portal",
        "role": "Kanungo",
        "description": "Review assigned land-record workflows and records within your authorized jurisdiction.",
        "links": [
            ("Government Workflows", "/government/workflows/"),
            ("Government Land Records", "/government/land-records/"),
            ("Government Land Parcels", "/government/land-parcels/"),
        ],
    },
    "tehsildar": {
        "title": "Tehsildar Portal",
        "role": "Tehsildar",
        "description": "Review assigned cases and land-record workflows within your authorized jurisdiction.",
        "links": [
            ("Government Workflows", "/government/workflows/"),
            ("Government Court Cases", "/government/court-cases/"),
            ("Government Land Records", "/government/land-records/"),
        ],
    },
    "government-officer": {
        "title": "Government Officer Portal",
        "role": "Government Officer",
        "description": "Access government workflows and records allowed by your role and active area assignment.",
        "links": [
            ("Government Workflows", "/government/workflows/"),
            ("Government Land Records", "/government/land-records/"),
            ("Government Land Parcels", "/government/land-parcels/"),
            ("Government Court Cases", "/government/court-cases/"),
            ("Map Corrections", "/government/map-corrections/"),
        ],
    },
    "registrar": {
        "title": "Land Registrar Portal",
        "role": "Land Registrar",
        "description": "Access registration workflows and land records allowed by your role and jurisdiction.",
        "links": [
            ("Government Workflows", "/government/workflows/"),
            ("Government Land Records", "/government/land-records/"),
            ("Government Land Parcels", "/government/land-parcels/"),
            ("Government Court Cases", "/government/court-cases/"),
            ("Map Corrections", "/government/map-corrections/"),
        ],
    },
    "fard": {
        "title": "Fard Officer Portal",
        "role": "Fard Officer",
        "description": "Access Fard requests and related land records allowed by your role and jurisdiction.",
        "links": [
            ("Fard Requests", "/government/fard-requests/"),
            ("Fard Review", "/government/fard-review/"),
            ("Government Land Records", "/government/land-records/"),
            ("Verify Fard", "/fard/verify/"),
        ],
    },
    "auditor": {
        "title": "Auditor Portal",
        "role": "Auditor",
        "description": "Access permitted records and audit-related workflows within your assigned jurisdiction.",
        "links": [
            ("Government Workflows", "/government/workflows/"),
            ("Government Land Records", "/government/land-records/"),
            ("Government Court Cases", "/government/court-cases/"),
            ("Verify Fard", "/fard/verify/"),
        ],
    },
    "inspector": {
        "title": "Inspector Portal",
        "role": "Inspector",
        "description": "View government workflows within your authorized jurisdiction. Review and approval actions are restricted to the designated workflow roles.",
        "links": [
            ("Government Workflows", "/government/workflows/"),
        ],
    },
    "judge": {
        "title": "Judicial Portal",
        "role": "Judge",
        "description": "Read-only access to court cases within your assigned jurisdiction.",
        "links": [
            ("Government Court Cases", "/government/court-cases/"),
        ],
    },
    "bank": {
        "title": "Bank Officer Portal",
        "role": "Bank Officer",
        "description": "Manage permitted land mortgage and release operations.",
        "links": [
            ("Bank Mortgages", "/bank/mortgages/"),
        ],
    },
    "fbr": {
        "title": "FBR Officer Portal",
        "role": "FBR Officer",
        "description": "Access tax analytics and property tax-clearance functions.",
        "links": [
            ("FBR Tax Analytics", "/government/tax-analytics/"),
            ("FBR Property Clearance", "/fbr/clearance/"),
        ],
    },
    "admin": {
        "title": "System Admin Portal",
        "role": "__superuser__",
        "description": "System administration entry point. Only a Django superuser can access this portal.",
        "links": [
            ("Django Administration", "/admin/"),
            ("System Monitoring Dashboard", "/monitoring/"),
            ("Tax Analytics", "/government/tax-analytics/"),
            ("Bank Mortgages", "/bank/mortgages/"),
            ("Government Workflows", "/government/workflows/"),
            ("Government Land Records", "/government/land-records/"),
            ("Government Land Parcels", "/government/land-parcels/"),
            ("Government Court Cases", "/government/court-cases/"),
            ("Fard Requests", "/government/fard-requests/"),
            ("Fard Verify", "/fard/verify/"),
            ("Court Cases", "/government/court-cases/"),
            ("FBR Clearance", "/fbr/clearance/"),
            ("Verify Land", "/verify-land/"),
            ("Verify Users", "/verify-user/"),
            ("Land Transfer History", "/land-transfer-history/"),
            ("All Workflows", "/government/workflows/"),
            ("Map Corrections", "/government/map-corrections/"),
        ],
    },
}


def authorized_portal_for_user(user, requested=""):
    """Return an authorized portal key; never trust the selected portal alone."""
    if not user.is_authenticated:
        return None

    if user.is_superuser:
        return "admin"

    # Staff without an active jurisdiction assignment must not fall through
    # to the citizen portal.
    role_to_key = (
        ("Patwari", "patwari"),
        ("Kanungo", "kanungo"),
        ("Tehsildar", "tehsildar"),
        ("Government Officer", "government-officer"),
        ("Land Registrar", "registrar"),
        ("Fard Officer", "fard"),
        ("Auditor", "auditor"),
        ("Inspector", "inspector"),
        ("Judge", "judge"),
    )

    user_roles = set(user.groups.values_list("name", flat=True))
    government_group_roles = set(GOVERNMENT_ONLY_ROLES)

    authorized = []

    # Bank and FBR roles are controlled by their own group-based views.
    # They do not use GovernmentStaffAssignment jurisdiction records.
    if "Bank Officer" in user_roles and is_bank_officer(user):
        authorized.append("bank")
    if "FBR Officer" in user_roles:
        authorized.append("fbr")

    for role, key in role_to_key:
        if role not in user_roles:
            continue
        area_ids = area_ids_for_user(user, roles=(role,))
        if area_ids:
            authorized.append(key)

    if requested in authorized:
        return requested
    if authorized:
        return authorized[0]

    if user_roles.intersection(government_group_roles):
        return "access-denied"

    return "citizen"


class RolePortalView(LoginRequiredMixin, UserPassesTestMixin, TemplateView):
    template_name = "portals/role_portal.html"
    portal_key = None

    def dispatch(self, request, *args, **kwargs):
        if self.portal_key not in PORTALS:
            raise PermissionDenied("Unknown portal.")
        return super().dispatch(request, *args, **kwargs)

    def test_func(self):
        user = self.request.user
        key = self.portal_key
        config = PORTALS[key]

        if key == "admin":
            return user.is_superuser

        if config["role"] is None:
            # Government staff and superusers should not use the citizen portal.
            return (
                user.is_authenticated
                and not user.is_superuser
                and not user.groups.filter(
                    name__in=GOVERNMENT_ONLY_ROLES
                ).exists()
            )

        role = config["role"]
        if not user.groups.filter(name=role).exists():
            return False

        # Bank access requires an active bank assignment.
        if key == "bank":
            return is_bank_officer(user)

        # FBR access remains group-based.
        if key == "fbr":
            return True

        # All jurisdiction-based government roles, including Inspector
        # and Judge, require an active area assignment.
        area_ids = area_ids_for_user(user, roles=(role,))
        return bool(area_ids)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["portal"] = PORTALS[self.portal_key]
        context["portal_key"] = self.portal_key
        return context


class PortalAccessDeniedView(LoginRequiredMixin, TemplateView):
    template_name = "portals/access_denied.html"
