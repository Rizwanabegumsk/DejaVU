"""Production Supabase Authentication service (PKCE OAuth, Email/Password, Recovery, Sessions)."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import secrets
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import httpx

try:
    from dotenv import load_dotenv

    load_dotenv(dotenv_path=Path(__file__).resolve().parent / ".env")
except Exception:
    pass


def _get_config_value(*names: str, default: str = "") -> str:
    """Read configuration from environment variables first, falling back to st.secrets."""
    for name in names:
        val = os.getenv(name)
        if val is not None and str(val).strip():
            return str(val).strip()
    try:
        import streamlit as st  # local optional import

        secrets_obj = getattr(st, "secrets", None)
        if secrets_obj is not None:
            for name in names:
                try:
                    if name in secrets_obj:
                        val = secrets_obj[name]
                        if val is not None and str(val).strip():
                            return str(val).strip()
                except Exception:
                    continue
    except Exception:
        pass
    return default


DEFAULT_APP_URL = "http://localhost:8501"
PKCE_TTL_SECONDS = 900  # 15 minutes
USER_VERIFY_RECHECK_SECONDS = 60

SESSIONS_PATH = Path(__file__).parent / ".auth_sessions.json"
PKCE_PATH = Path(__file__).parent / ".auth_pkce.json"
PROFILES_PATH = Path(__file__).parent / "auth_profiles.json"


@dataclass
class AuthResult:
    ok: bool
    message: str = ""
    session_id: str | None = None
    user: dict[str, Any] | None = None
    needs_email_verification: bool = False
    is_recovery: bool = False
    redirect_url: str | None = None
    error_code: str | None = None


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def is_valid_email(email: str) -> bool:
    return bool(re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email.strip()))


def validate_password_strength(password: str) -> str | None:
    """Return an understandable validation error or None if valid."""
    if len(password) < 8:
        return "Password must be at least 8 characters long."
    if not re.search(r"[A-Za-z]", password):
        return "Password must include at least one letter."
    if not re.search(r"\d", password):
        return "Password must include at least one number."
    return None


def derive_initials(name: str, email: str) -> str:
    parts = [p for p in re.split(r"[\s._-]+", (name or "").strip() or (email or "dv").split("@")[0]) if p]
    if len(parts) >= 2:
        return (parts[0][0] + parts[1][0]).upper()
    if parts:
        return parts[0][:2].upper()
    return "DV"


def _generate_pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(48)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


def _read_json(path: Path, default: Any) -> Any:
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _write_json(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def _extract_profile(supabase_user: dict[str, Any]) -> dict[str, Any]:
    """Extract normalized profile from verified Supabase user payload."""
    user_id = str(supabase_user.get("id") or "")
    email = str(supabase_user.get("email") or "")
    meta = supabase_user.get("user_metadata") or {}
    app_meta = supabase_user.get("app_metadata") or {}

    provider = str(app_meta.get("provider") or "email").lower()
    if provider == "email" and isinstance(app_meta.get("providers"), list) and app_meta["providers"]:
        provider = str(app_meta["providers"][-1]).lower()

    display_name = (
        meta.get("full_name")
        or meta.get("name")
        or meta.get("user_name")
        or meta.get("preferred_username")
        or (email.split("@")[0].replace(".", " ").title() if email else "Developer")
    )
    avatar_url = str(meta.get("avatar_url") or meta.get("picture") or "")
    created_at = str(supabase_user.get("created_at") or _utc_now_iso())

    return {
        "user_id": user_id,
        "email": email,
        "display_name": str(display_name),
        "provider": provider,
        "avatar_url": avatar_url,
        "created_at": created_at,
        "initials": derive_initials(str(display_name), email),
    }


def _parse_supabase_error(resp: httpx.Response) -> tuple[str, str]:
    """Map Supabase GoTrue error responses to clean, safe user messages."""
    try:
        body = resp.json()
    except Exception:
        body = {}

    code = str(body.get("error_code") or body.get("error") or resp.status_code)
    raw_msg = str(body.get("msg") or body.get("error_description") or body.get("message") or "").strip()
    lower = f"{code} {raw_msg}".lower()

    if "invalid login credentials" in lower or "invalid_credentials" in lower:
        return "Invalid email or password. Please check your credentials and try again.", "invalid_credentials"
    if "email not confirmed" in lower or "email_not_confirmed" in lower:
        return "Your email address is not verified yet. Check your inbox or resend the verification email.", "email_not_confirmed"
    if "user already registered" in lower or "already been registered" in lower or "user_already_exists" in lower:
        return "An account with this email already exists. Please sign in instead.", "user_already_exists"
    if "over_email_send_rate_limit" in lower or "rate limit" in lower or resp.status_code == 429:
        return "Too many authentication requests. Please wait a minute before trying again.", "rate_limited"
    if "pkce" in lower or "code_verifier" in lower or "code challenge" in lower:
        return "OAuth sign-in session expired or did not match. Please try signing in again.", "pkce_mismatch"
    if "invalid_grant" in lower or "expired" in lower:
        return "Your authentication link or session has expired. Please try again.", "expired_grant"
    if "provider is not enabled" in lower or "unsupported provider" in lower:
        return "This OAuth provider is not enabled in your Supabase Authentication settings.", "provider_disabled"
    if resp.status_code >= 500:
        return "Authentication service is temporarily unavailable. Please try again.", "server_error"
    if raw_msg:
        return raw_msg, code
    return "Authentication request failed. Please try again.", code


class SupabaseAuthService:
    """Handles Supabase Auth API calls, PKCE state, profiles, and server-side sessions."""

    def __init__(
        self,
        supabase_url: str | None = None,
        supabase_publishable_key: str | None = None,
        supabase_anon_key: str | None = None,
        app_base_url: str | None = None,
        sessions_path: Path | None = None,
        pkce_path: Path | None = None,
        profiles_path: Path | None = None,
        http_client: httpx.Client | None = None,
    ) -> None:
        url = (
            supabase_url
            if supabase_url is not None
            else _get_config_value("SUPABASE_URL", "VITE_SUPABASE_URL", "NEXT_PUBLIC_SUPABASE_URL")
        ).strip().rstrip("/")
        explicit_key = supabase_publishable_key if supabase_publishable_key is not None else supabase_anon_key
        key = (
            explicit_key
            if explicit_key is not None
            else _get_config_value(
                "SUPABASE_PUBLISHABLE_KEY",
                "VITE_SUPABASE_PUBLISHABLE_KEY",
                "NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY",
                "SUPABASE_ANON_KEY",
                "VITE_SUPABASE_ANON_KEY",
                "NEXT_PUBLIC_SUPABASE_ANON_KEY",
            )
        ).strip()

        self.supabase_url = url
        self.publishable_key = key
        self.app_base_url = (
            app_base_url if app_base_url is not None else (_get_config_value("APP_BASE_URL") or DEFAULT_APP_URL)
        ).strip().rstrip("/")
        self.sso_domain = _get_config_value("SUPABASE_SSO_DOMAIN")
        self.sso_provider_id = _get_config_value("SUPABASE_SSO_PROVIDER_ID")

        self.sessions_path = sessions_path or SESSIONS_PATH
        self.pkce_path = pkce_path or PKCE_PATH
        self.profiles_path = profiles_path or PROFILES_PATH
        self._http_client = http_client

    @property
    def anon_key(self) -> str:
        """Backward-compatible alias for publishable_key."""
        return self.publishable_key

    @property
    def is_configured(self) -> bool:
        return bool(self.supabase_url and self.publishable_key)

    @property
    def sso_configured(self) -> bool:
        return self.is_configured and bool(self.sso_domain or self.sso_provider_id)

    def _headers(self, access_token: str | None = None) -> dict[str, str]:
        headers = {
            "apikey": self.publishable_key,
            "Content-Type": "application/json",
        }
        if access_token:
            headers["Authorization"] = f"Bearer {access_token}"
        return headers

    def get_auth_settings(self) -> dict[str, Any]:
        """Query Supabase /auth/v1/settings to verify connectivity and enabled OAuth providers."""
        if not self.is_configured:
            return {"reachable": False, "error": "Supabase URL or publishable key missing."}
        try:
            resp = self._request("GET", "/auth/v1/settings")
            if resp.status_code == 200:
                data = resp.json() if resp.content else {}
                ext = data.get("external") or {}
                return {
                    "reachable": True,
                    "email_enabled": bool(ext.get("email", True)),
                    "google_enabled": bool(ext.get("google", False)),
                    "github_enabled": bool(ext.get("github", False)),
                    "saml_enabled": bool(ext.get("saml", False)),
                    "mailer_autoconfirm": bool(data.get("mailer_autoconfirm", False)),
                    "disable_signup": bool(data.get("disable_signup", False)),
                }
            msg, code = _parse_supabase_error(resp)
            return {"reachable": False, "error": msg, "code": code}
        except httpx.HTTPError:
            return {"reachable": False, "error": "Could not reach Supabase Auth endpoint."}

    def _request(
        self,
        method: str,
        endpoint: str,
        *,
        json_body: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None,
        access_token: str | None = None,
    ) -> httpx.Response:
        url = f"{self.supabase_url}{endpoint}"
        headers = self._headers(access_token=access_token)
        if self._http_client is not None:
            return self._http_client.request(method, url, json=json_body, params=params, headers=headers, timeout=15.0)
        with httpx.Client(timeout=15.0) as client:
            return client.request(method, url, json=json_body, params=params, headers=headers)

    def _upsert_profile(self, profile: dict[str, Any]) -> dict[str, Any]:
        """Store/update profile keyed strictly by verified user_id to prevent duplicates or unsafe email merging."""
        user_id = profile.get("user_id")
        if not user_id:
            return profile
        profiles: dict[str, dict[str, Any]] = _read_json(self.profiles_path, {})
        existing = profiles.get(user_id, {})
        merged = {
            **existing,
            **{k: v for k, v in profile.items() if v != ""},
            "last_sign_in_at": _utc_now_iso(),
        }
        if not merged.get("created_at"):
            merged["created_at"] = _utc_now_iso()
        profiles[user_id] = merged
        _write_json(self.profiles_path, profiles)
        return merged

    def list_remembered_accounts(self) -> list[dict[str, Any]]:
        """List previously signed-in user profiles (non-sensitive display metadata only)."""
        profiles: dict[str, dict[str, Any]] = _read_json(self.profiles_path, {})
        items = list(profiles.values())
        items.sort(key=lambda p: p.get("last_sign_in_at", ""), reverse=True)
        return items

    def _create_server_session(self, token_payload: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        """Persist Supabase tokens server-side behind an opaque random session_id."""
        user_raw = token_payload.get("user") or {}
        profile = self._upsert_profile(_extract_profile(user_raw))

        expires_in = int(token_payload.get("expires_in") or 3600)
        expires_at = int(token_payload.get("expires_at") or (time.time() + expires_in))

        session_id = secrets.token_urlsafe(32)
        sessions: dict[str, dict[str, Any]] = _read_json(self.sessions_path, {})
        sessions[session_id] = {
            "access_token": token_payload.get("access_token", ""),
            "refresh_token": token_payload.get("refresh_token", ""),
            "expires_at": expires_at,
            "verified_at": int(time.time()),
            "user": profile,
        }
        _write_json(self.sessions_path, sessions)
        return session_id, profile

    def _store_pkce_verifier(self, provider: str, verifier: str) -> None:
        now = int(time.time())
        records: list[dict[str, Any]] = _read_json(self.pkce_path, [])
        records = [r for r in records if now - int(r.get("created_at", 0)) < PKCE_TTL_SECONDS]
        records.insert(0, {"provider": provider, "verifier": verifier, "created_at": now})
        _write_json(self.pkce_path, records[:16])

    def _get_recent_pkce_verifiers(self) -> list[dict[str, Any]]:
        now = int(time.time())
        records: list[dict[str, Any]] = _read_json(self.pkce_path, [])
        return [r for r in records if now - int(r.get("created_at", 0)) < PKCE_TTL_SECONDS]

    def _consume_pkce_verifier(self, verifier: str) -> None:
        records: list[dict[str, Any]] = _read_json(self.pkce_path, [])
        records = [r for r in records if r.get("verifier") != verifier]
        _write_json(self.pkce_path, records)

    def build_oauth_authorize_url(self, provider: str, redirect_to: str | None = None) -> tuple[str | None, str | None]:
        """Build an official Supabase OAuth PKCE authorize URL (Google select_account / GitHub)."""
        if not self.is_configured:
            return None, "Supabase Auth is not configured. Set SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY in .env."

        verifier, challenge = _generate_pkce_pair()
        self._store_pkce_verifier(provider, verifier)

        params: dict[str, str] = {
            "provider": provider,
            "redirect_to": (redirect_to or self.app_base_url).rstrip("/"),
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
        if provider == "google":
            params["prompt"] = "select_account"
            params["access_type"] = "offline"

        return f"{self.supabase_url}/auth/v1/authorize?{urlencode(params)}", None

    def exchange_pkce_code(self, auth_code: str) -> AuthResult:
        """Exchange an OAuth or recovery PKCE authorization code with Supabase Auth."""
        if not self.is_configured:
            return AuthResult(ok=False, message="Supabase Auth is not configured.", error_code="not_configured")

        verifiers = self._get_recent_pkce_verifiers()
        if not verifiers:
            return AuthResult(
                ok=False,
                message="OAuth session expired before callback completed. Please try signing in again.",
                error_code="missing_pkce_verifier",
            )

        last_err_msg = "Could not complete OAuth verification."
        last_err_code = "pkce_failed"
        for entry in verifiers:
            verifier = str(entry.get("verifier") or "")
            try:
                resp = self._request(
                    "POST",
                    "/auth/v1/token",
                    params={"grant_type": "pkce"},
                    json_body={"auth_code": auth_code, "code_verifier": verifier},
                )
            except httpx.HTTPError:
                return AuthResult(
                    ok=False,
                    message="Network error while verifying login with Supabase. Please try again.",
                    error_code="network_error",
                )

            if resp.status_code == 200:
                payload = resp.json()
                self._consume_pkce_verifier(verifier)
                session_id, profile = self._create_server_session(payload)
                return AuthResult(
                    ok=True,
                    message=f"Signed in as {profile['display_name']}.",
                    session_id=session_id,
                    user=profile,
                )

            last_err_msg, last_err_code = _parse_supabase_error(resp)
            if last_err_code != "pkce_mismatch":
                break

        return AuthResult(ok=False, message=last_err_msg, error_code=last_err_code)

    def verify_token_hash(self, token_hash: str, verify_type: str) -> AuthResult:
        """Verify email confirmation or password recovery token_hash via Supabase /auth/v1/verify."""
        if not self.is_configured:
            return AuthResult(ok=False, message="Supabase Auth is not configured.", error_code="not_configured")

        try:
            resp = self._request(
                "POST",
                "/auth/v1/verify",
                json_body={"token_hash": token_hash, "type": verify_type},
            )
        except httpx.HTTPError:
            return AuthResult(
                ok=False,
                message="Network error verifying your email link. Please try again.",
                error_code="network_error",
            )

        if resp.status_code == 200:
            payload = resp.json()
            session_id, profile = self._create_server_session(payload)
            return AuthResult(
                ok=True,
                message="Verification succeeded.",
                session_id=session_id,
                user=profile,
                is_recovery=(verify_type == "recovery"),
            )

        msg, code = _parse_supabase_error(resp)
        return AuthResult(ok=False, message=msg, error_code=code)

    def sign_up_with_email(
        self,
        display_name: str,
        email: str,
        password: str,
        confirm_password: str,
        redirect_to: str | None = None,
    ) -> AuthResult:
        """Register a new user via Supabase /auth/v1/signup."""
        clean_name = display_name.strip()
        clean_email = email.strip().lower()

        if not clean_name:
            return AuthResult(ok=False, message="Display Name is required.", error_code="validation")
        if not is_valid_email(clean_email):
            return AuthResult(ok=False, message="Please enter a valid email address.", error_code="validation")
        pw_err = validate_password_strength(password)
        if pw_err:
            return AuthResult(ok=False, message=pw_err, error_code="validation")
        if password != confirm_password:
            return AuthResult(ok=False, message="Passwords do not match.", error_code="validation")
        if not self.is_configured:
            return AuthResult(
                ok=False,
                message="Supabase Auth is not configured. Set SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY in .env.",
                error_code="not_configured",
            )

        verifier, challenge = _generate_pkce_pair()
        self._store_pkce_verifier("signup", verifier)

        try:
            resp = self._request(
                "POST",
                "/auth/v1/signup",
                params={"redirect_to": (redirect_to or self.app_base_url).rstrip("/")},
                json_body={
                    "email": clean_email,
                    "password": password,
                    "data": {"full_name": clean_name},
                    "code_challenge": challenge,
                    "code_challenge_method": "S256",
                },
            )
        except httpx.HTTPError:
            return AuthResult(
                ok=False,
                message="Network error while creating your account. Please try again.",
                error_code="network_error",
            )

        if resp.status_code not in (200, 201):
            msg, code = _parse_supabase_error(resp)
            return AuthResult(ok=False, message=msg, error_code=code)

        payload = resp.json()
        # Supabase returns empty identities[] for duplicate unconfirmed/obfuscated accounts when email enum protection is on
        user_obj = payload.get("user") or payload
        identities = user_obj.get("identities")
        if isinstance(identities, list) and len(identities) == 0:
            return AuthResult(
                ok=False,
                message="An account with this email already exists. Please sign in or reset your password.",
                error_code="user_already_exists",
            )

        if payload.get("access_token"):
            session_id, profile = self._create_server_session(payload)
            return AuthResult(
                ok=True,
                message=f"Account created and signed in as {profile['display_name']}.",
                session_id=session_id,
                user=profile,
            )

        return AuthResult(
            ok=True,
            message=f"Account created! We sent a verification link to {clean_email}. Confirm your email, then sign in.",
            needs_email_verification=True,
        )

    def sign_in_with_email(self, email: str, password: str) -> AuthResult:
        """Sign in with email & password via Supabase /auth/v1/token?grant_type=password."""
        clean_email = email.strip().lower()
        if not is_valid_email(clean_email):
            return AuthResult(ok=False, message="Please enter a valid email address.", error_code="validation")
        if not password:
            return AuthResult(ok=False, message="Please enter your password.", error_code="validation")
        if not self.is_configured:
            return AuthResult(
                ok=False,
                message="Supabase Auth is not configured. Set SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY in .env.",
                error_code="not_configured",
            )

        try:
            resp = self._request(
                "POST",
                "/auth/v1/token",
                params={"grant_type": "password"},
                json_body={"email": clean_email, "password": password},
            )
        except httpx.HTTPError:
            return AuthResult(
                ok=False,
                message="Network error while signing in. Please try again.",
                error_code="network_error",
            )

        if resp.status_code != 200:
            msg, code = _parse_supabase_error(resp)
            return AuthResult(
                ok=False,
                message=msg,
                needs_email_verification=(code == "email_not_confirmed"),
                error_code=code,
            )

        payload = resp.json()
        session_id, profile = self._create_server_session(payload)
        return AuthResult(
            ok=True,
            message=f"Welcome back, {profile['display_name']}.",
            session_id=session_id,
            user=profile,
        )

    def resend_verification_email(self, email: str) -> AuthResult:
        clean_email = email.strip().lower()
        if not is_valid_email(clean_email):
            return AuthResult(ok=False, message="Enter a valid email address first.", error_code="validation")
        if not self.is_configured:
            return AuthResult(ok=False, message="Supabase Auth is not configured.", error_code="not_configured")

        try:
            resp = self._request(
                "POST",
                "/auth/v1/resend",
                json_body={"type": "signup", "email": clean_email},
            )
        except httpx.HTTPError:
            return AuthResult(ok=False, message="Network error resending verification email.", error_code="network_error")

        if resp.status_code in (200, 201, 204):
            return AuthResult(ok=True, message=f"Verification email sent to {clean_email}.")
        msg, code = _parse_supabase_error(resp)
        return AuthResult(ok=False, message=msg, error_code=code)

    def request_password_reset(self, email: str, redirect_to: str | None = None) -> AuthResult:
        """Send a real password reset email via Supabase /auth/v1/recover."""
        clean_email = email.strip().lower()
        if not is_valid_email(clean_email):
            return AuthResult(ok=False, message="Please enter your registered email address.", error_code="validation")
        if not self.is_configured:
            return AuthResult(
                ok=False,
                message="Supabase Auth is not configured. Set SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY in .env.",
                error_code="not_configured",
            )

        verifier, challenge = _generate_pkce_pair()
        self._store_pkce_verifier("recovery", verifier)

        try:
            resp = self._request(
                "POST",
                "/auth/v1/recover",
                params={"redirect_to": (redirect_to or self.app_base_url).rstrip("/")},
                json_body={
                    "email": clean_email,
                    "code_challenge": challenge,
                    "code_challenge_method": "S256",
                },
            )
        except httpx.HTTPError:
            return AuthResult(
                ok=False,
                message="Network error requesting password reset. Please try again.",
                error_code="network_error",
            )

        if resp.status_code in (200, 201, 204):
            return AuthResult(
                ok=True,
                message=f"If an account exists for {clean_email}, a password reset link has been sent.",
            )
        msg, code = _parse_supabase_error(resp)
        return AuthResult(ok=False, message=msg, error_code=code)

    def update_password(self, session_id: str, new_password: str, confirm_password: str) -> AuthResult:
        """Update the authenticated user's password via Supabase PUT /auth/v1/user."""
        pw_err = validate_password_strength(new_password)
        if pw_err:
            return AuthResult(ok=False, message=pw_err, error_code="validation")
        if new_password != confirm_password:
            return AuthResult(ok=False, message="Passwords do not match.", error_code="validation")

        sessions: dict[str, dict[str, Any]] = _read_json(self.sessions_path, {})
        sess = sessions.get(session_id)
        if not sess or not sess.get("access_token"):
            return AuthResult(ok=False, message="Reset session expired. Request a new password reset link.", error_code="expired")

        try:
            resp = self._request(
                "PUT",
                "/auth/v1/user",
                access_token=sess["access_token"],
                json_body={"password": new_password},
            )
        except httpx.HTTPError:
            return AuthResult(ok=False, message="Network error updating password.", error_code="network_error")

        if resp.status_code == 200:
            return AuthResult(ok=True, message="Password updated successfully. You are signed in.")
        msg, code = _parse_supabase_error(resp)
        return AuthResult(ok=False, message=msg, error_code=code)

    def initiate_sso(self, redirect_to: str | None = None) -> AuthResult:
        """Start real Enterprise SAML/OIDC SSO when configured in Supabase."""
        if not self.sso_configured:
            return AuthResult(
                ok=False,
                message="Enterprise SSO is not configured yet (requires SUPABASE_SSO_DOMAIN or SUPABASE_SSO_PROVIDER_ID).",
                error_code="sso_not_configured",
            )

        body: dict[str, Any] = {"redirect_to": (redirect_to or self.app_base_url).rstrip("/")}
        if self.sso_provider_id:
            body["provider_id"] = self.sso_provider_id
        else:
            body["domain"] = self.sso_domain

        try:
            resp = self._request("POST", "/auth/v1/sso", json_body=body)
        except httpx.HTTPError:
            return AuthResult(ok=False, message="Network error contacting SSO provider.", error_code="network_error")

        if resp.status_code == 200:
            url = (resp.json() or {}).get("url")
            if url:
                return AuthResult(ok=True, redirect_url=str(url))
        msg, code = _parse_supabase_error(resp)
        return AuthResult(ok=False, message=msg, error_code=code)

    def restore_session(self, session_id: str) -> AuthResult:
        """Validate and restore a server-side session, refreshing expired access tokens automatically."""
        if not session_id or not self.is_configured:
            return AuthResult(ok=False, error_code="no_session")

        sessions: dict[str, dict[str, Any]] = _read_json(self.sessions_path, {})
        sess = sessions.get(session_id)
        if not sess:
            return AuthResult(ok=False, error_code="not_found")

        now = int(time.time())
        expires_at = int(sess.get("expires_at") or 0)
        access_token = str(sess.get("access_token") or "")
        refresh_token = str(sess.get("refresh_token") or "")

        # Refresh token automatically when close to or past expiration
        if expires_at and now >= expires_at - 60:
            if not refresh_token:
                self._delete_session(session_id)
                return AuthResult(ok=False, message="Your session has expired. Please sign in again.", error_code="expired")
            try:
                r_resp = self._request(
                    "POST",
                    "/auth/v1/token",
                    params={"grant_type": "refresh_token"},
                    json_body={"refresh_token": refresh_token},
                )
            except httpx.HTTPError:
                return AuthResult(ok=False, message="Could not verify session with auth server.", error_code="network_error")

            if r_resp.status_code != 200:
                self._delete_session(session_id)
                return AuthResult(ok=False, message="Your session has expired. Please sign in again.", error_code="expired")

            payload = r_resp.json()
            access_token = str(payload.get("access_token") or "")
            refresh_token = str(payload.get("refresh_token") or refresh_token)
            expires_in = int(payload.get("expires_in") or 3600)
            expires_at = int(payload.get("expires_at") or (now + expires_in))
            profile = self._upsert_profile(_extract_profile(payload.get("user") or {}))
            sess.update({
                "access_token": access_token,
                "refresh_token": refresh_token,
                "expires_at": expires_at,
                "verified_at": now,
                "user": profile,
            })
            sessions[session_id] = sess
            _write_json(self.sessions_path, sessions)
            return AuthResult(ok=True, session_id=session_id, user=profile)

        # Periodically re-verify access token against /auth/v1/user (every 60s)
        verified_at = int(sess.get("verified_at") or 0)
        if now - verified_at >= USER_VERIFY_RECHECK_SECONDS:
            try:
                u_resp = self._request("GET", "/auth/v1/user", access_token=access_token)
            except httpx.HTTPError:
                return AuthResult(ok=True, session_id=session_id, user=sess.get("user"))

            if u_resp.status_code != 200:
                self._delete_session(session_id)
                return AuthResult(ok=False, message="Session is no longer valid. Please sign in again.", error_code="invalid_token")

            profile = self._upsert_profile(_extract_profile(u_resp.json()))
            sess["verified_at"] = now
            sess["user"] = profile
            sessions[session_id] = sess
            _write_json(self.sessions_path, sessions)

        return AuthResult(ok=True, session_id=session_id, user=sess.get("user"))

    def _delete_session(self, session_id: str) -> None:
        sessions: dict[str, dict[str, Any]] = _read_json(self.sessions_path, {})
        if session_id in sessions:
            del sessions[session_id]
            _write_json(self.sessions_path, sessions)

    def logout(self, session_id: str | None) -> None:
        """Terminate DejaVu Log server session and revoke token at Supabase (does not log out Google/GitHub)."""
        if not session_id:
            return
        sessions: dict[str, dict[str, Any]] = _read_json(self.sessions_path, {})
        sess = sessions.get(session_id)
        if sess and sess.get("access_token") and self.is_configured:
            try:
                self._request("POST", "/auth/v1/logout", access_token=str(sess["access_token"]))
            except Exception:
                pass
        self._delete_session(session_id)
