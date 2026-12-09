from django.http import HttpResponse
from django.shortcuts import redirect

STAFF_GROUPS = {
    "Patwari", "Kanungo", "Tehsildar", "Government Officer",
    "Land Registrar", "Inspector", "Fard Officer", "Auditor", "Judge",
    "Bank Officer", "FBR Officer",
}
CITIZEN_PREFIXES = ("/user/",)
def home_for(user):
    from app.portal_views import authorized_portal_for_user

    portal = authorized_portal_for_user(user)
    if not portal or portal == "access-denied":
        return "/portal/access-denied/"

    return "/portal/%s/" % portal


class CitizenOnlyGuard:
    """Staff cannot use /user/ pages. Only superusers see /dashboard/."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        u = request.user
        if u.is_authenticated and not u.is_superuser:
            if request.path == "/dashboard/":
                return redirect(home_for(u))
            if (request.path.startswith(CITIZEN_PREFIXES)
                    and u.groups.filter(name__in=STAFF_GROUPS).exists()):
                return HttpResponse("403 Forbidden: citizen page", status=403)
        return self.get_response(request)
