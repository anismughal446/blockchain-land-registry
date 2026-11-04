from django.http import HttpResponse

STAFF_GROUPS = {
    "Patwari", "Kanungo", "Tehsildar", "Government Officer",
    "Land Registrar", "Fard Officer", "Auditor", "Judge",
    "Bank Officer", "FBR Officer",
}
CITIZEN_PREFIXES = ("/user/",)


class CitizenOnlyGuard:
    """Staff accounts cannot use citizen pages (/user/...)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        u = request.user
        if (request.path.startswith(CITIZEN_PREFIXES)
                and u.is_authenticated and not u.is_superuser
                and u.groups.filter(name__in=STAFF_GROUPS).exists()):
            return HttpResponse("403 Forbidden: citizen page", status=403)
        return self.get_response(request)
