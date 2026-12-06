from dataclasses import dataclass
from urllib.parse import quote, urlsplit

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import URLValidator

MUMBLE_APP = "allianceauth.services.modules.mumble"
DEFAULT_PORT = 64738
DEFAULT_NAME = "Mumble (Secondary)"

validate_mumble_url = URLValidator(schemes=["mumble"])


@dataclass(frozen=True)
class SecondaryServer:
    name: str
    address: str
    port: int
    allowed_groups: frozenset[str] | None = None

    def permits(self, user) -> bool:
        if not has_mumble_permission(user):
            return False
        return self.allowed_groups is None or (
            bool(self.allowed_groups)
            and not self.allowed_groups.isdisjoint(user.groups.values_list("name", flat=True))
        )

    @property
    def is_ipv6(self) -> bool:
        return ":" in self.address

    def connect_url(self, username: str) -> str:
        host = f"[{self.address}]" if self.is_ipv6 else self.address
        return f"mumble://{quote(username, safe='')}@{host}:{self.port}/"


def has_mumble_permission(user) -> bool:
    return user.is_authenticated and user.is_active and user.has_perm("mumble.access_mumble")


def get_secondary_server() -> SecondaryServer | None:
    """Read the connection details used by installs predating Django Admin configuration."""
    address = getattr(settings, "MUMBLE_SECONDARY_ADDRESS", "")
    if not isinstance(address, str):
        raise ValueError("MUMBLE_SECONDARY_ADDRESS must be a string.")
    address = address.strip()
    if not address:
        return None

    port = getattr(settings, "MUMBLE_SECONDARY_PORT", None)
    if port is not None and (type(port) is not int or not 1 <= port <= 65535):
        raise ValueError("MUMBLE_SECONDARY_PORT must be an integer from 1 to 65535.")

    name = getattr(settings, "MUMBLE_SECONDARY_NAME", DEFAULT_NAME)
    if not isinstance(name, str) or not name.strip():
        raise ValueError("MUMBLE_SECONDARY_NAME must be a non-empty string.")

    groups = getattr(settings, "MUMBLE_SECONDARY_ALLOWED_GROUPS", None)
    if groups is not None:
        if not isinstance(groups, (list, tuple)) or not all(
            isinstance(group, str) and group.strip() for group in groups
        ):
            raise ValueError(
                "MUMBLE_SECONDARY_ALLOWED_GROUPS must be a list or tuple of non-empty group names, or None."
            )
        groups = frozenset(groups)

    try:
        host, port = parse_endpoint(address, port)
    except ValueError as error:
        raise ValueError(f"MUMBLE_SECONDARY_ADDRESS {error}") from None

    return SecondaryServer(name.strip(), host, port, groups)


def parse_endpoint(address: str, port: int | None = None) -> tuple[str, int]:
    address = address.strip()
    if "://" not in address:
        if address.count(":") > 1 and not address.startswith("["):
            address = f"[{address}]"
        address = f"mumble://{address}"

    try:
        if "\\" in address or any(char.isspace() or ord(char) < 32 for char in address):
            raise ValueError
        validate_mumble_url(address)
        parsed = urlsplit(address)
        host, url_port = parsed.hostname, parsed.port
        if host is None or parsed.username is not None or url_port == 0:
            raise ValueError
        return host.encode("idna").decode("ascii"), port or url_port or DEFAULT_PORT
    except (ValidationError, ValueError):
        raise ValueError(
            "must be a public hostname, IP address, or credential-free mumble:// URL with a valid port."
        ) from None
