from django.apps import AppConfig, apps
from django.core.checks import Error, Tags, register

from .config import MUMBLE_APP


class SecondaryMumbleConfig(AppConfig):
    name = "aa_mumble_secondary"
    verbose_name = "Secondary Mumble"

    def ready(self):
        register(Tags.compatibility)(check_secondary_mumble)


def check_secondary_mumble(app_configs, **kwargs):
    if not apps.is_installed(MUMBLE_APP):
        return [Error(
            "Secondary Mumble requires Alliance Auth's built-in Mumble app.",
            hint=f"Add {MUMBLE_APP!r} to INSTALLED_APPS and configure MUMBLE_URL.",
            id="aa_mumble_secondary.E002",
        )]

    return []
