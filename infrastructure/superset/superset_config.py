import os
from pathlib import Path
from urllib.parse import quote

SECRET_KEY = os.environ["DPB_SUPERSET_SECRET"]
SQLALCHEMY_DATABASE_URI = (
    f"sqlite:///{Path(os.environ['DPB_SUPERSET_HOME']) / 'metadata.sqlite'}"
)
CACHE_CONFIG = {"CACHE_TYPE": "SimpleCache", "CACHE_DEFAULT_TIMEOUT": 300}
DATA_CACHE_CONFIG = {
    "CACHE_TYPE": "chart_cache.ChartCache",
    "CACHE_DEFAULT_TIMEOUT": 300,
    "CACHE_KEY_PREFIX": f"dpb:superset:{os.environ['DPB_SUPERSET_RUN']}:",
    "CACHE_REDIS_URL": (
        f"redis://:{quote(os.getenv('DPB_REDIS_PASSWORD', 'dpb_local_redis'), safe='')}"
        f"@127.0.0.1:{int(os.getenv('DPB_REDIS_PORT', '16379'))}/0"
    ),
}
FEATURE_FLAGS = {"GLOBAL_ASYNC_QUERIES": False}
TALISMAN_ENABLED = False
