from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.test import TestCase, override_settings
from django.urls import reverse

from allianceauth.authentication.models import UserProfile
from allianceauth.eveonline.models import EveCharacter
from allianceauth.services.modules.mumble.models import MumbleServerServer, MumbleUser

from aa_mumble_secondary.models import SecondaryMumbleSettings


class ServicesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        permission = Permission.objects.get(content_type__app_label="mumble", codename="access_mumble")
        cls.alice = cls.make_user("alice", 1001, permission)
        cls.bob = cls.make_user("bob", 1002, permission)
        cls.new_member = cls.make_user("new-member", 1003, permission)
        cls.denied_member = cls.make_user("denied-member", 1004)
        MumbleUser(user=cls.alice, username="Alice @ Fleet", pwhash="test-alice-password-hash").save()
        MumbleUser(user=cls.bob, username="Bob_Fleet", pwhash="test-bob-password-hash").save()
        MumbleUser(user=cls.denied_member, username="Denied_Fleet", pwhash="test-denied-password-hash").save()

    @staticmethod
    def make_user(name, character_id, permission=None):
        user = get_user_model().objects.create_user(name)
        character = EveCharacter.objects.create(
            character_id=character_id, character_name=name, corporation_id=101,
        )
        UserProfile.objects.filter(user=user).update(main_character=character)
        if permission:
            user.user_permissions.add(permission)
        return user

    def test_both_cards_render_with_separate_endpoints_and_shared_password_controls(self):
        self.client.force_login(self.alice)
        response = self.client.get(reverse("services:services"))

        self.assertTemplateUsed(response, "services/mumble/mumble_service_ctrl.html")
        self.assertTemplateUsed(response, "aa_mumble_secondary/service.html")
        self.assertContains(response, 'href="mumble://Alice%20%40%20Fleet@primary.example.test"')
        self.assertContains(response, 'href="mumble://Alice%20%40%20Fleet@1.1.1.1:64738/"', count=2)
        self.assertContains(response, '<h5 class="card-title">Fleet Mumble</h5>', html=True)
        self.assertContains(response, 'id="mumble-secondary-address">1.1.1.1</span>')
        self.assertContains(response, 'id="mumble-secondary-port">64738</span>')
        self.assertContains(response, 'data-mumble-copy="mumble-secondary-address"')
        self.assertContains(response, 'data-mumble-copy="mumble-secondary-port"')
        self.assertContains(response, 'data-mumble-copy="mumble-secondary-username"')
        self.assertContains(response, f'href="{reverse("mumble:set_password")}"', count=2)
        self.assertContains(response, f'href="{reverse("mumble:reset_password")}"', count=2)
        self.assertContains(response, f'href="{reverse("mumble:deactivate")}"', count=1)

    def test_account_details_come_from_the_signed_in_user(self):
        for user, own_name, other_name, other_user in (
            (self.alice, "Alice @ Fleet", "Bob_Fleet", self.bob),
            (self.bob, "Bob_Fleet", "Alice @ Fleet", self.alice),
        ):
            with self.subTest(user=user.username):
                self.client.force_login(user)
                response = self.client.get(reverse("services:services"), {"user_id": other_user.pk})
                self.assertContains(response, f'class="text-break">{own_name}</span>')
                self.assertNotContains(response, other_name)
                self.assertNotContains(response, "password-hash")

    def test_authorized_member_can_activate_through_stock_mumble_url(self):
        self.client.force_login(self.new_member)
        services_url = reverse("services:services")
        activation_url = reverse("mumble:activate")
        response = self.client.get(services_url)

        self.assertContains(response, "Fleet Mumble")
        self.assertContains(response, f'href="{activation_url}"', count=2)
        self.assertNotContains(response, "data-mumble-copy")
        self.assertNotContains(response, "mumble://")
        self.assertNotContains(response, "Bob_Fleet")

        activation = self.client.get(activation_url)
        self.assertTemplateUsed(activation, "services/service_credentials.html")
        password = activation.context["credentials"]["password"]
        activated = self.client.get(services_url)
        self.assertContains(activated, 'href="mumble://new-member@1.1.1.1:64738/"', count=2)
        self.assertNotContains(activated, password)

    def test_permission_required_even_if_a_mumble_account_exists(self):
        self.client.force_login(self.denied_member)
        response = self.client.get(reverse("services:services"))

        self.assertNotContains(response, "Fleet Mumble")
        self.assertNotContains(response, "Denied_Fleet")
        self.assertNotContains(response, "1.1.1.1")

    @override_settings(MUMBLE_SECONDARY_ALLOWED_GROUPS=["Fleet Comms", "Command"])
    def test_only_members_of_allowed_groups_with_mumble_permission_get_secondary_card(self):
        fleet_comms = Group.objects.create(name="Fleet Comms")
        command = Group.objects.create(name="Command")
        self.alice.groups.add(fleet_comms)
        self.new_member.groups.add(command)
        self.denied_member.groups.add(fleet_comms)
        services_url = reverse("services:services")

        for user in (self.alice, self.new_member):
            with self.subTest(user=user.username):
                self.client.force_login(user)
                response = self.client.get(services_url)
                self.assertTemplateUsed(response, "aa_mumble_secondary/service.html")
                self.assertTemplateUsed(response, "services/mumble/mumble_service_ctrl.html")

        self.client.force_login(self.bob)
        response = self.client.get(services_url)
        self.assertContains(response, 'href="mumble://Bob_Fleet@primary.example.test"')
        self.assertNotContains(response, "Fleet Mumble")
        self.assertNotContains(response, "1.1.1.1")

        self.client.force_login(self.denied_member)
        response = self.client.get(services_url)
        self.assertNotContains(response, "Fleet Mumble")

    @override_settings(MUMBLE_SECONDARY_ALLOWED_GROUPS=["Fleet Comms"])
    def test_removing_group_membership_hides_secondary_card_on_next_request(self):
        group = Group.objects.create(name="Fleet Comms")
        self.alice.groups.add(group)
        self.client.force_login(self.alice)
        services_url = reverse("services:services")
        self.assertTemplateUsed(self.client.get(services_url), "aa_mumble_secondary/service.html")

        self.alice.groups.remove(group)
        response = self.client.get(services_url)
        self.assertTemplateUsed(response, "services/mumble/mumble_service_ctrl.html")
        self.assertNotContains(response, "Fleet Mumble")
        self.assertTrue(MumbleUser.objects.filter(user=self.alice).exists())

    @override_settings(MUMBLE_SECONDARY_ALLOWED_GROUPS=[])
    def test_empty_allowlist_hides_secondary_card(self):
        self.client.force_login(self.alice)
        response = self.client.get(reverse("services:services"))

        self.assertTemplateUsed(response, "services/mumble/mumble_service_ctrl.html")
        self.assertNotContains(response, "Fleet Mumble")

    def test_admin_policy_controls_card_and_connection_details(self):
        record = MumbleServerServer.objects.create(name="Secondary Auth record")
        policy = SecondaryMumbleSettings.objects.create(
            name="Admin Fleet", address="mumble://secondary.example.test:64740/", authenticator=record,
            show_on_services=True, allow_logins=True,
        )
        group = Group.objects.create(name="Fleet Admin Group")
        policy.groups.add(group)
        self.alice.groups.add(group)
        services_url = reverse("services:services")

        self.client.force_login(self.bob)
        response = self.client.get(services_url)
        self.assertTemplateUsed(response, "services/mumble/mumble_service_ctrl.html")
        self.assertNotContains(response, "Admin Fleet")

        self.client.force_login(self.alice)
        response = self.client.get(services_url)
        self.assertContains(response, "Admin Fleet")
        self.assertContains(response, "secondary.example.test:64740", count=2)

        policy.allow_logins = False
        policy.save(update_fields=["allow_logins"])
        response = self.client.get(services_url)
        self.assertContains(response, "Logins disabled")
        self.assertNotContains(response, "secondary.example.test")
        self.assertTemplateUsed(response, "services/mumble/mumble_service_ctrl.html")

        policy.show_on_services = False
        policy.save(update_fields=["show_on_services"])
        response = self.client.get(services_url)
        self.assertNotContains(response, "Admin Fleet")
        self.assertNotContains(response, "Fleet Mumble")
        self.assertContains(response, 'href="mumble://Alice%20%40%20Fleet@primary.example.test"')

    def test_visible_servers_have_independent_group_access_and_copy_controls(self):
        xyz_record = MumbleServerServer.objects.create(pk=2, name="XYZ record", virtual_servers="2")
        abc_record = MumbleServerServer.objects.create(pk=3, name="ABC record", virtual_servers="3")
        xyz = SecondaryMumbleSettings.objects.create(
            authenticator=xyz_record, name="XYZ", address="xyz.example.test:64740",
            show_on_services=True, allow_logins=True,
        )
        abc = SecondaryMumbleSettings.objects.create(
            authenticator=abc_record, name="ABC", address="abc.example.test:64741",
            show_on_services=True, allow_logins=True,
        )
        groups = {number: Group.objects.create(name=f"Group {number}") for number in (1, 2, 3, 4, 6)}
        xyz.groups.add(groups[1], groups[2], groups[3])
        abc.groups.add(groups[1], groups[4], groups[6])
        self.alice.groups.add(groups[1], groups[2])
        self.bob.groups.add(groups[4])
        services_url = reverse("services:services")

        self.client.force_login(self.alice)
        response = self.client.get(services_url)
        self.assertContains(response, '<h5 class="card-title">XYZ</h5>', count=1, html=True)
        self.assertContains(response, '<h5 class="card-title">ABC</h5>', count=1, html=True)
        self.assertContains(response, 'id="mumble-secondary-2-address">xyz.example.test</span>')
        self.assertContains(response, 'id="mumble-secondary-3-port">64741</span>')
        self.assertContains(response, 'data-mumble-status="mumble-secondary-2-copy-status"', count=3)
        self.assertContains(response, 'data-mumble-status="mumble-secondary-3-copy-status"', count=3)
        self.assertContains(response, "aa_mumble_secondary/copy.js", count=1)

        self.client.force_login(self.bob)
        response = self.client.get(services_url)
        self.assertContains(response, 'href="mumble://Bob_Fleet@abc.example.test:64741/"', count=2)
        self.assertNotContains(response, "xyz.example.test")
        self.assertContains(response, 'href="mumble://Bob_Fleet@primary.example.test"')

    def test_anonymous_visitor_is_redirected_to_login(self):
        services_url = reverse("services:services")
        response = self.client.get(services_url)
        self.assertRedirects(response, f'{reverse("auth_login_user")}?next={services_url}', fetch_redirect_response=False)

    def test_impersonated_session_does_not_render_secondary_card(self):
        self.client.force_login(self.alice)
        session = self.client.session
        session["hijack_history"] = [self.bob.pk]
        session.save()

        response = self.client.get(reverse("services:services"))
        self.assertNotContains(response, "Fleet Mumble")
        self.assertTemplateUsed(response, "services/mumble/mumble_service_ctrl.html")

    @override_settings(MUMBLE_SECONDARY_ADDRESS="")
    def test_blank_address_leaves_stock_card_available(self):
        self.client.force_login(self.alice)
        response = self.client.get(reverse("services:services"))

        self.assertTemplateUsed(response, "services/mumble/mumble_service_ctrl.html")
        self.assertNotContains(response, "Fleet Mumble")

    @override_settings(MUMBLE_SECONDARY_ADDRESS="mumble://test-user:test-password@other.example.test")
    def test_credentials_in_configuration_are_rejected(self):
        self.client.force_login(self.alice)
        response = self.client.get(reverse("services:services"))

        self.assertNotContains(response, "Fleet Mumble")
        self.assertNotContains(response, "test-password@")
