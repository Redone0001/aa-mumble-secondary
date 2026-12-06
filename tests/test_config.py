from django.test import SimpleTestCase, override_settings

from allianceauth.services.hooks import ServicesHook

from aa_mumble_secondary.config import get_secondary_server


class ConfigTests(SimpleTestCase):
    def test_the_stock_service_owns_mumble_permission_lifecycle(self):
        owners = [svc.name for svc in ServicesHook.get_services() if svc.access_perm == "mumble.access_mumble"]
        self.assertEqual(owners, ["mumble"])

    def test_default_and_embedded_ports(self):
        for address, expected_port in (
            ("mumble.example.test", 64738),
            ("1.1.1.1:64738", 64738),
            ("mumble://mumble.example.test:64739/", 64739),
        ):
            with self.subTest(address=address), self.settings(MUMBLE_SECONDARY_ADDRESS=address):
                self.assertEqual(get_secondary_server().port, expected_port)

    @override_settings(MUMBLE_SECONDARY_ADDRESS="mumble://[2001:db8::1]:64739/", MUMBLE_SECONDARY_PORT=64740)
    def test_explicit_port_overrides_url_port_and_ipv6_is_bracketed(self):
        server = get_secondary_server()
        self.assertEqual(server.address, "2001:db8::1")
        self.assertEqual(server.connect_url("A:B@C/D"), "mumble://A%3AB%40C%2FD@[2001:db8::1]:64740/")

    def test_invalid_addresses_report_the_setting_without_its_value(self):
        for address in (
            "https://mumble.example.test/",
            "mumble://test-user:test-password@mumble.example.test/",
            "mumble://mumble.example.test:0/",
            "mumble://[2001:db8::1]extra/",
            "mumble://mumble.example.test:65536/",
        ):
            with self.subTest(address=address), self.settings(MUMBLE_SECONDARY_ADDRESS=address):
                with self.assertRaisesRegex(ValueError, "MUMBLE_SECONDARY_ADDRESS") as caught:
                    get_secondary_server()
                self.assertNotIn(address, str(caught.exception))

    @override_settings(MUMBLE_SECONDARY_PORT=True)
    def test_port_must_be_an_integer(self):
        with self.assertRaisesRegex(ValueError, "MUMBLE_SECONDARY_PORT"):
            get_secondary_server()

    def test_allowed_groups_reject_invalid_settings(self):
        for groups in ("Fleet Comms", ["Fleet Comms", " "], [1]):
            with self.subTest(groups=groups), self.settings(MUMBLE_SECONDARY_ALLOWED_GROUPS=groups):
                with self.assertRaisesRegex(ValueError, "MUMBLE_SECONDARY_ALLOWED_GROUPS"):
                    get_secondary_server()
