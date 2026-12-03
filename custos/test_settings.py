from core.settings import *  # noqa: F403,F401
from copy import deepcopy
DATABASES = deepcopy(DATABASES)
DATABASES["default"]["TEST"] = {"NAME": "test_axion_custos"}
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]

