from importlib.util import find_spec
from types import SimpleNamespace
from unittest import skipIf, skipUnless
from unittest.mock import Mock, patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

import allianceauth
from allianceauth.authentication.models import UserProfile
from allianceauth.eveonline.models import EveCharacter
from allianceauth.services.modules.mumble.models import MumbleServerServer, MumbleUser

from aa_mumble_secondary.admission import guard_callbacks, restrict_authenticate
from aa_mumble_secondary.models import SecondaryMumbleSettings


class SecondaryAdmissionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.primary = MumbleServerServer.objects.create(pk=1, name="Primary Auth record", virtual_servers="1")
        cls.secondary = MumbleServerServer.objects.create(
            pk=2, name="Secondary Auth record", virtual_servers="2", secret="test-ice-secret",
        )
        cls.policy = SecondaryMumbleSettings.objects.create(
            authenticator=cls.secondary, address="1.1.1.1", allow_logins=True,
        )
        cls.group = Group.objects.create(name="Fleet Comms")
        cls.policy.groups.add(cls.group)

        cls.member = get_user_model().objects.create_user("member")
        permission = Permission.objects.get(content_type__app_label="mumble", codename="access_mumble")
        cls.member.user_permissions.add(permission)
        cls.member.groups.add(cls.group)
        MumbleUser(user=cls.member, username="Member_Fleet", pwhash="test-hash").save()

    def setUp(self):
        self.member_id = self.member.pk + self.secondary.offset
        self.stock_authenticate = Mock(return_value=(self.member_id, "Member Fleet", "Fleet-Comms,Member"))
        self.authenticate = restrict_authenticate(self.stock_authenticate, self.secondary)
        self.current = SimpleNamespace(ctx={"secret": self.secondary.secret})

    def try_login(self, username="Member_Fleet"):
        return self.authenticate(username, "test-password", [], "certificate", True, self.current)

    def test_allowed_member_uses_stock_authentication_even_when_card_is_hidden(self):
        self.assertFalse(self.policy.show_on_services)
        self.assertEqual(self.try_login(), (self.member_id, "Member Fleet", ["Fleet-Comms", "Member"]))
        self.stock_authenticate.assert_called_once()

    def test_group_removal_or_login_toggle_rejects_direct_login(self):
        self.member.groups.remove(self.group)
        self.assertEqual(self.try_login(), (-1, "", []))
        self.member.groups.add(self.group)

        self.policy.allow_logins = False
        self.policy.save(update_fields=["allow_logins"])
        self.assertEqual(self.try_login(), (-1, "", []))
        self.stock_authenticate.assert_not_called()

    def test_invalid_password_and_unknown_user_cannot_fall_back_to_native_login(self):
        self.stock_authenticate.return_value = (-2, None, None)
        self.assertEqual(self.try_login(), (-1, "", []))
        self.assertEqual(self.try_login("Unknown"), (-1, "", []))
        self.stock_authenticate.assert_called_once()

    def test_login_policy_is_selected_by_authenticator_record(self):
        record = MumbleServerServer.objects.create(
            pk=3, name="Other secondary Auth record", virtual_servers="3", secret="other-test-ice-secret",
        )
        other_policy = SecondaryMumbleSettings.objects.create(
            authenticator=record, name="Other server", address="other.example.test", allow_logins=True,
        )
        other_group = Group.objects.create(name="Other Fleet")
        other_policy.groups.add(other_group)
        authenticate = restrict_authenticate(self.stock_authenticate, record)
        current = SimpleNamespace(ctx={"secret": record.secret})

        self.assertEqual(authenticate("Member_Fleet", "pw", [], "cert", True, current)[0], -1)
        self.assertEqual(self.try_login()[0], self.member_id)
        self.member.groups.add(other_group)
        self.assertEqual(authenticate("Member_Fleet", "pw", [], "cert", True, current)[0], self.member_id)

        self.policy.allow_logins = False
        self.policy.save(update_fields=["allow_logins"])
        self.assertEqual(self.try_login()[0], -1)
        self.assertEqual(authenticate("Member_Fleet", "pw", [], "cert", True, current)[0], self.member_id)

    def test_ice_secret_protects_the_callback_and_superuser_uses_native_login(self):
        self.assertEqual(self.try_login("SuperUser"), (-2, "", []))
        self.current.ctx = {"secret": "wrong"}
        self.assertEqual(self.try_login("SuperUser"), (-1, "", []))
        self.assertEqual(self.try_login(), (-1, "", []))
        self.stock_authenticate.assert_not_called()

    def test_command_will_not_run_for_primary_record_or_overlapping_target(self):
        with self.assertRaisesMessage(CommandError, "selected in Django Admin"):
            call_command("mumble_secondary_authenticator", "--server_id=1")

        self.primary.virtual_servers = "1,2"
        self.primary.save(update_fields=["virtual_servers"])
        with self.assertRaisesMessage(CommandError, "same Ice endpoint and virtual server"):
            call_command("mumble_secondary_authenticator", "--server_id=2")

    @skipIf(find_spec("Ice"), "Requires a web-only installation without Ice")
    def test_missing_ice_reports_the_installed_auth_version(self):
        with self.assertRaisesMessage(CommandError, f"allianceauth[mumble]=={allianceauth.__version__}"):
            call_command("mumble_secondary_authenticator", "--server-id=2")

    @skipUnless(find_spec("Ice"), "Requires allianceauth[mumble]")
    def test_stock_authenticator_enforces_policy_through_ice(self):
        import Ice
        from allianceauth.services.modules.mumble import authenticator

        character = EveCharacter.objects.create(
            character_id=94000123, character_name="Fleet Pilot", corporation_id=101, corporation_ticker="ABC",
        )
        UserProfile.objects.filter(user=self.member).update(main_character=character)
        self.member.mumble.update_password("test-password")
        self.secondary.virtual_servers = "0"
        self.secondary.watchdog = 0
        self.secondary.save(update_fields=["virtual_servers", "watchdog"])

        # Keep the real Slice, callback adapter and stock runner. Replace the network endpoints.
        server = Mock()
        server.id.return_value = 0
        server.ice_context.return_value = server
        server.getConf.return_value = ""
        meta = Mock()
        meta.ice_context.return_value = meta
        meta.getServer.return_value = server
        meta.getBootedServers.return_value = [server]
        communicator = Mock()
        stock_runner = authenticator._run_ice_app_compat

        def run_offline(app, args, initdata):
            # Auth loads the MumbleServer module from the configured Slice just before this call.
            with (
                patch("MumbleServer.MetaPrx.uncheckedCast", return_value=meta),
                patch.object(Ice, "initialize", return_value=communicator),
            ):
                return stock_runner(app, args, initdata)

        with Ice.initialize() as ice, patch.object(authenticator, "_run_ice_app_compat", run_offline):
            communicator.createObjectAdapterWithEndpoints.return_value = ice.createObjectAdapter("")
            call_command("mumble_secondary_authenticator", "--server-id=2")
            self.assertIs(authenticator._run_ice_app_compat, run_offline)
            meta.getServer.assert_called_once_with(0)
            server.setConf.assert_called_once_with("forceExternalAuth", "true")
            proxy = server.setAuthenticator.call_args.args[0].ice_context(self.current.ctx)

            def login():
                return proxy.authenticate("Member_Fleet", "test-password", [], "certificate", True)

            user_id, name, groups = login()
            self.assertEqual(user_id, self.member_id)
            self.assertEqual(name, "[ABC]Fleet Pilot")
            self.assertIn("Fleet-Comms", groups)
            self.policy.groups.clear()
            self.assertEqual(login(), (-1, "", []))

    def test_admission_gate_is_installed_before_attachment_and_scoped_to_secondary(self):
        app = Mock()
        servant = SimpleNamespace(authenticate=self.stock_authenticate)
        app.adapter.find.return_value = servant
        server = app.meta.getServer.return_value.ice_context.return_value
        server.getConf.side_effect = ["", "true"]

        def verify_before_attach(*args, **kwargs):
            self.assertIsNot(servant.authenticate, self.stock_authenticate)
            server.setConf.assert_called_once_with("forceExternalAuth", "true")
            return True

        app.attachCallbacks.side_effect = verify_before_attach
        with patch("aa_mumble_secondary.admission.close_old_connections"):
            guard_callbacks(app, self.secondary, 2)
            self.assertTrue(app.attachCallbacks())
            self.assertTrue(app.attachCallbacks(quiet=True))
            self.assertEqual(servant.authenticate("Member_Fleet", "pw", [], "cert", True, self.current)[0], self.member_id)
        self.assertEqual(app.meta.getServer.call_count, 2)
        app.meta.getServer.assert_called_with(2)
