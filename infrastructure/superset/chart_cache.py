from flask_caching.backends.rediscache import RedisCache


class ChartCache(RedisCache):
    """Skip writes for charts whose cache is disabled.

    Superset 5.0 bypasses cache reads for a timeout of -1 but still stores the result,
    and the Redis backend treats -1 as "never expire".
    """

    def set(self, key, value, timeout=None):
        if timeout == -1:
            return True
        return super().set(key, value, timeout=timeout)
