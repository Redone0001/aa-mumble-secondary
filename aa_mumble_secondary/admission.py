import logging

from django.db import close_old_connections

from allianceauth.services.modules.mumble.models import MumbleUser

from .models import SecondaryMumbleSettings

logger = logging.getLogger(__name__)


def restrict_authenticate(authenticate, record):
    """Guard the stock Ice callback before checking a member's shared Mumble password."""

    def guarded(name, pw, certlist, certhash, certstrong, current=None):
        if current is None or current.ctx.get("secret") != record.secret:
            return -1, "", []
        if name == "SuperUser":
            return -2, "", []

        try:
            close_old_connections()
            account = MumbleUser.objects.select_related("user").get(username=name)
            policies = SecondaryMumbleSettings.objects.filter(authenticator_id=record.pk, allow_logins=True)
            if not policies.allowed_for(account.user).exists():
                return -1, "", []

            user_id, display_name, groups = authenticate(name, pw, certlist, certhash, certstrong, current)
            if user_id != account.pk + record.offset:
                return -1, "", []

            # Early Auth v5 releases return a comma-separated string for the Ice group list.
            if isinstance(groups, str):
                groups = groups.split(",") if groups else []
            return user_id, display_name, groups
        except MumbleUser.DoesNotExist:
            return -1, "", []
        except Exception:
            logger.exception("Secondary Mumble could not verify a login for Auth server record %s.", record.pk)
            return -1, "", []
        finally:
            close_old_connections()

    return guarded


def guard_callbacks(app, record, virtual_server_id):
    """Add the gate to the stock servant before Auth exposes its proxy to Mumble."""
    attach_callbacks = app.attachCallbacks
    guarded_servant = None

    def attach(*args, **kwargs):
        nonlocal guarded_servant
        servant = app.adapter.find(app.auth.ice_getIdentity())
        if servant is None or not callable(getattr(servant, "authenticate", None)):
            raise RuntimeError("The Alliance Auth authenticator did not expose a compatible Ice callback.")
        if servant is not guarded_servant:
            servant.authenticate = restrict_authenticate(servant.authenticate, record)
            guarded_servant = servant

        server = app.meta.getServer(virtual_server_id)
        if server is None:
            raise RuntimeError(f"Mumble virtual server {virtual_server_id} does not exist on the secondary Ice endpoint.")
        server = server.ice_context(app.request_context)
        if server.getConf("forceExternalAuth").strip().lower() not in {"true", "1"}:
            server.setConf("forceExternalAuth", "true")
        return attach_callbacks(*args, **kwargs)

    app.attachCallbacks = attach
