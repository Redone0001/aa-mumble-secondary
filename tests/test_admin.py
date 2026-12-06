from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.test import TestCase
from django.urls import reverse

from allianceauth.services.modules.mumble.models import MumbleServerServer

from aa_mumble_secondary.models import SecondaryMumbleSettings


class SecondaryAdminTests(TestCase):
    def test_admin_can_save_settings_and_groups(self):
        administrator = get_user_model().objects.create_superuser("administrator")
        self.client.force_login(administrator)
        group = Group.objects.create(name="Fleet Comms")
        authenticator = MumbleServerServer.objects.create(name="Existing secondary", pk=2)

        response = self.client.post(reverse("admin:aa_mumble_secondary_secondarymumblesettings_add"), {
            "name": "Admin Fleet",
            "address": "mumble://1.1.1.1:64738/",
            "authenticator": authenticator.pk,
            "show_on_services": "on",
            "restrict_to_groups": "on",
            "groups": [group.pk],
        })

        self.assertEqual(response.status_code, 302)
        policy = SecondaryMumbleSettings.objects.get()
        self.assertEqual(policy.authenticator_id, 2)
        self.assertEqual(policy.connection().port, 64738)
        self.assertTrue(policy.show_on_services)
        self.assertFalse(policy.allow_logins)
        self.assertEqual(list(policy.groups.all()), [group])

    def test_admin_can_add_multiple_rows_tied_to_distinct_authenticator_records(self):
        administrator = get_user_model().objects.create_superuser("administrator")
        self.client.force_login(administrator)
        records = [
            MumbleServerServer.objects.create(pk=2, name="Existing secondary", virtual_servers="2"),
            MumbleServerServer.objects.create(pk=3, name="Existing tertiary", virtual_servers="3"),
        ]
        add_url = reverse("admin:aa_mumble_secondary_secondarymumblesettings_add")

        form = self.client.get(add_url)
        self.assertContains(form, "#2 Existing secondary")
        self.assertContains(form, "#3 Existing tertiary")

        for record, name in zip(records, ("XYZ", "ABC")):
            response = self.client.post(add_url, {
                "authenticator": record.pk,
                "name": name,
                "address": f"{name.lower()}.example.test",
            })
            self.assertEqual(response.status_code, 302)

        response = self.client.post(add_url, {
            "authenticator": records[0].pk,
            "name": "Duplicate XYZ",
            "address": "other.example.test",
        })
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["adminform"].form.errors)
        self.assertEqual(
            list(SecondaryMumbleSettings.objects.order_by("authenticator_id").values_list("authenticator_id", "name")),
            [(2, "XYZ"), (3, "ABC")],
        )
