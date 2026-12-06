from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from .config import DEFAULT_NAME, SecondaryServer, has_mumble_permission, parse_endpoint


class SecondaryMumbleSettingsQuerySet(models.QuerySet):
    def allowed_for(self, user):
        if not has_mumble_permission(user):
            return self.none()
        return self.filter(models.Q(restrict_to_groups=False) | models.Q(groups__user=user)).distinct()


class SecondaryMumbleSettings(models.Model):
    id = models.BigAutoField(primary_key=True)
    name = models.CharField("display name", max_length=100, default=DEFAULT_NAME)
    address = models.CharField("public address", max_length=2048, help_text="Hostname, IP address, or Mumble URL.")
    port = models.PositiveIntegerField(
        blank=True, null=True, validators=[MinValueValidator(1), MaxValueValidator(65535)],
        help_text="Leave blank to use the port in the URL or 64738.",
    )
    authenticator = models.OneToOneField(
        "mumble.MumbleServerServer", on_delete=models.PROTECT,
        help_text="Select the existing Auth authenticator record for the secondary Mumble server.",
    )
    show_on_services = models.BooleanField("show on Services", default=False)
    allow_logins = models.BooleanField(
        "allow member logins", default=False,
        help_text="Applies to new connections handled by the secondary authenticator command.",
    )
    restrict_to_groups = models.BooleanField(
        default=True, help_text="Require membership in at least one of the selected groups.",
    )
    groups = models.ManyToManyField("auth.Group", blank=True, verbose_name="allowed groups")
    objects = SecondaryMumbleSettingsQuerySet.as_manager()

    class Meta:
        verbose_name = "secondary server"
        verbose_name_plural = "secondary servers"

    def __str__(self):
        return self.name

    def clean(self):
        super().clean()
        if self.address:
            try:
                parse_endpoint(self.address, self.port)
            except ValueError as error:
                raise ValidationError({"address": f"The public address {error}"}) from None

    def connection(self) -> SecondaryServer:
        host, port = parse_endpoint(self.address, self.port)
        return SecondaryServer(self.name, host, port)
