from django.template.loader import render_to_string
from django.utils.functional import cached_property

from allianceauth import hooks
from allianceauth.services.hooks import ServicesHook

from .config import get_secondary_server, has_mumble_permission
from .models import SecondaryMumbleSettings


class SecondaryMumbleService(ServicesHook):
    def __init__(self):
        super().__init__()
        self.name = "mumble_secondary"
        self.service_ctrl_template = "aa_mumble_secondary/services.html"

    @cached_property
    def legacy_server(self):
        if SecondaryMumbleSettings.objects.exists():
            return None
        try:
            return get_secondary_server()
        except ValueError:
            return None

    def _visible_settings(self, user):
        return SecondaryMumbleSettings.objects.allowed_for(user).filter(show_on_services=True).order_by("authenticator_id")

    def _legacy_server_for(self, user):
        if has_mumble_permission(user) and self.legacy_server and self.legacy_server.permits(user):
            return self.legacy_server
        return None

    def show_service_ctrl(self, user):
        # Stock Mumble claims this permission for Auth's account lifecycle signals.
        return self._visible_settings(user).exists() or self._legacy_server_for(user) is not None

    def render_services_ctrl(self, request):
        # Recent Auth v5 releases use django-hijack for staff impersonation.
        if getattr(request, "session", {}).get("hijack_history"):
            return ""

        user = request.user
        connections = []
        for policy in self._visible_settings(user):
            try:
                server = policy.connection()
            except ValueError:
                continue
            connections.append((server, f"mumble-secondary-{policy.authenticator_id}", policy.allow_logins))

        if not connections:
            legacy = self._legacy_server_for(user)
            if legacy is None:
                return ""
            connections.append((legacy, "mumble-secondary", True))

        account = getattr(user, "mumble", None) if any(allow_logins for _, _, allow_logins in connections) else None
        username = account.username if account else ""
        cards = [
            {
                "server": server,
                "key": key,
                "username": username if allow_logins else "",
                "logins_disabled": not allow_logins,
                "connect_url": server.connect_url(username) if username and allow_logins else "",
            }
            for server, key, allow_logins in connections
        ]

        urls = self.Urls()
        urls.auth_activate = "mumble:activate"
        urls.auth_set_password = "mumble:set_password"
        urls.auth_reset_password = "mumble:reset_password"

        return render_to_string(self.service_ctrl_template, {
            "cards": cards,
            "has_connection_details": any(card["connect_url"] for card in cards),
            "urls": urls,
        }, request=request)


@hooks.register("services_hook")
def register_secondary_mumble() -> ServicesHook:
    return SecondaryMumbleService()
