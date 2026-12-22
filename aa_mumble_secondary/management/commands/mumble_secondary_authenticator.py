from django.core.management.base import BaseCommand, CommandError

import allianceauth
from allianceauth.services.modules.mumble.models import MumbleServerServer

from aa_mumble_secondary.admission import guard_callbacks
from aa_mumble_secondary.models import SecondaryMumbleSettings


class Command(BaseCommand):
    help = "Run the group-aware Mumble authenticator for the configured secondary server."

    def add_arguments(self, parser):
        parser.add_argument("--server-id", "--server_id", type=int, required=True)

    def handle(self, *args, server_id, **options):
        policy = SecondaryMumbleSettings.objects.select_related("authenticator").filter(authenticator_id=server_id).first()
        if policy is None:
            raise CommandError("The server ID must match the secondary authenticator record selected in Django Admin.")

        record = policy.authenticator
        if not record.secret:
            raise CommandError("Configure the Ice write secret on the secondary Auth server record.")
        try:
            virtual_servers = set(record.virtual_servers_list())
            if len(virtual_servers) != 1:
                raise CommandError("The secondary Auth server record must select one Mumble virtual server.")
            virtual_server_id, = virtual_servers
            other_records = MumbleServerServer.objects.filter(ip=record.ip, port=record.port).exclude(pk=record.pk)
            if any(virtual_server_id in other.virtual_servers_list() for other in other_records):
                raise CommandError("Another Auth server record targets the same Ice endpoint and virtual server.")
        except ValueError as error:
            raise CommandError("Check the virtual server IDs on Auth records using the secondary Ice endpoint.") from error

        try:
            from allianceauth.services.modules.mumble import authenticator
        except ImportError as error:
            raise CommandError(
                f"Could not load the Mumble authenticator ({error}). "
                f"Check that 'allianceauth[mumble]=={allianceauth.__version__}' is installed in this environment."
            ) from error

        run_stock_app = getattr(authenticator, "_run_ice_app_compat", None)
        if not callable(run_stock_app):
            raise CommandError("This Alliance Auth version does not expose a compatible Mumble Ice runner.")

        def run_secondary_app(app, args, initdata):
            guard_callbacks(app, record, virtual_server_id)
            result = run_stock_app(app, args[:1], initdata)
            if result:
                raise RuntimeError(f"The secondary Mumble authenticator exited with status {result}.")
            return result

        # This command runs in the dedicated secondary process. The primary runs the stock command.
        authenticator._run_ice_app_compat = run_secondary_app
        try:
            authenticator.main(server_id=server_id)
        finally:
            authenticator._run_ice_app_compat = run_stock_app
