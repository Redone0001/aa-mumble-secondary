from django import forms
from django.contrib import admin

from .models import SecondaryMumbleSettings


class AuthenticatorRecordChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return f"#{obj.pk} {obj.name}"


@admin.register(SecondaryMumbleSettings)
class SecondaryMumbleSettingsAdmin(admin.ModelAdmin):
    list_display = ("name", "authenticator_record", "show_on_services", "allow_logins", "restrict_to_groups")
    list_select_related = ("authenticator",)
    ordering = ("authenticator_id",)
    filter_horizontal = ("groups",)
    fields = (
        "authenticator", "name", "address", "port", "show_on_services", "allow_logins", "restrict_to_groups", "groups",
    )

    @admin.display(description="Mumble authenticator record", ordering="authenticator_id")
    def authenticator_record(self, obj):
        return f"#{obj.authenticator_id} {obj.authenticator.name}"

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == "authenticator":
            kwargs["form_class"] = AuthenticatorRecordChoiceField
        return super().formfield_for_foreignkey(db_field, request, **kwargs)

    def has_delete_permission(self, request, obj=None):
        return False
