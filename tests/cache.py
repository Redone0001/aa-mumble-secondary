from django.core.cache.backends.locmem import LocMemCache


class TestCache(LocMemCache):
    """Answer Alliance Auth's Redis startup probes for the in-memory test cache."""

    @property
    def client(self):
        return self

    def get_client(self, write=True):
        return self

    def ping(self):
        return True

    def info(self):
        return {"redis_version": "8.0.0"}
