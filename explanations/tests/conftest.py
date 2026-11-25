"""Keep verification caches visible under the current pipeline's artifact rule."""
from pathlib import Path


def pytest_configure(config):
    # Pre-create the directory so pytest does not add its default '*' ignore file.
    cache=Path(config.getini('cache_dir'))
    if not cache.is_absolute():cache=config.rootpath/cache
    cache.mkdir(parents=True,exist_ok=True)
