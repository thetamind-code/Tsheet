"""The password new users start with when nobody types one for them.

Used for users a superuser creates (single or bulk import) without a password, and for the sample manager and
employee that come with every free trial. To use a different one without changing code, set DEFAULT_USER_PASSWORD
in the server's .env (it must meet the normal password policy). People should change it after their first sign-in.
The trial's own admin is NOT given this password: they get a personal "set your password" link instead.
"""
import os

DEFAULT_USER_PASSWORD = os.getenv("DEFAULT_USER_PASSWORD") or "Password123!"
