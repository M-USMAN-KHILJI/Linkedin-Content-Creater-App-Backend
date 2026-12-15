import hashlib
import secrets


def generate_otp_code() -> str:
    """6-digit numeric code, matching the frontend's OTP input (OtpVerification screen)."""
    return f"{secrets.randbelow(1_000_000):06d}"


def hash_otp_code(code: str) -> str:
    # The OTP is short-lived and low-entropy, so a fast, deterministic hash is
    # fine here (unlike passwords, which use argon2 in core/security.py).
    return hashlib.sha256(code.encode("utf-8")).hexdigest()


def verify_otp_code(code: str, code_hash: str) -> bool:
    return secrets.compare_digest(hash_otp_code(code), code_hash)
