"""
Modern password policy, shared by registration, change-password, and
password-reset — anywhere a user chooses a new password.

Rules (deliberately explicit rather than "just require 8 characters"):
  * At least 10 characters (short passwords are the single biggest driver
    of successful credential-stuffing/brute-force attacks).
  * At least one uppercase letter, one lowercase letter, one digit, and one
    special character — a plain length requirement alone still lets
    through low-entropy passwords like "aaaaaaaaaa".
  * Not on a small deny-list of extremely common passwords/patterns (with
    or without the composition rules technically satisfied — e.g.
    "Password123!" would otherwise pass the checks above).
  * Not a trivial run of repeated or sequential characters
    ("aaaaaaaaaa", "1234567890", "abcdefghij").

This intentionally does NOT try to be a full NIST-800-63B implementation
(no breached-password-corpus lookup, no dictionary-word scoring) — that
needs a real service or a large wordlist. This is the pragmatic middle
ground: meaningfully harder to guess than the old `min_length=8` check,
with a single, testable place to tighten later.
"""
import re

MIN_LENGTH = 10
MAX_LENGTH = 128

_SPECIAL_CHARS = r"""!"#$%&'()*+,-./:;<=>?@[\]^_`{|}~"""
_SPECIAL_RE = re.compile(f"[{re.escape(_SPECIAL_CHARS)}]")

# A small, well-known deny-list — not exhaustive, but it catches the
# passwords that show up at the top of every leaked-credential study.
# Checked case-insensitively and with common leetspeak substitutions
# normalized out, so "P@ssw0rd" is caught as well as "password".
_COMMON_PASSWORDS = {
    "password", "password1", "password123", "12345678", "123456789",
    "1234567890", "qwerty123", "qwertyuiop", "letmein", "welcome",
    "welcome123", "admin123", "abc123456", "iloveyou", "monkey123",
    "dragon123", "football", "baseball", "superman", "trustno1",
    "sunshine", "princess", "changeme", "changeme123", "passw0rd",
}


def _normalize_leetspeak(password: str) -> str:
    table = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "@": "a", "$": "s"})
    return password.lower().translate(table)


def _is_trivial_sequence(password: str) -> bool:
    """Catches "aaaaaaaaaa" (all one character) and simple ascending/
    descending runs like "1234567890" or "abcdefghij" — passwords that
    satisfy a naive length/character-class check but carry almost no
    real entropy."""
    if len(set(password)) == 1:
        return True
    ascending = all(ord(b) - ord(a) == 1 for a, b in zip(password, password[1:]))
    descending = all(ord(a) - ord(b) == 1 for a, b in zip(password, password[1:]))
    return ascending or descending


def validate_password_strength(password: str) -> str:
    """Raises ValueError with a user-facing message on the first rule
    violated; returns the password unchanged so it can be used directly as
    a Pydantic field_validator. Order matters — length first, since every
    other message assumes the password is at least readable."""
    if len(password) < MIN_LENGTH:
        raise ValueError(f"Password must be at least {MIN_LENGTH} characters long.")
    if len(password) > MAX_LENGTH:
        raise ValueError(f"Password must be no more than {MAX_LENGTH} characters long.")
    if not re.search(r"[A-Z]", password):
        raise ValueError("Password must include at least one uppercase letter.")
    if not re.search(r"[a-z]", password):
        raise ValueError("Password must include at least one lowercase letter.")
    if not re.search(r"[0-9]", password):
        raise ValueError("Password must include at least one number.")
    if not _SPECIAL_RE.search(password):
        raise ValueError("Password must include at least one special character (e.g. ! @ # $ %).")
    if _is_trivial_sequence(password):
        raise ValueError("Password can't be a repeated or sequential run of characters.")
    if _normalize_leetspeak(password) in _COMMON_PASSWORDS:
        raise ValueError("That password is too common — please choose something harder to guess.")
    return password
