"""Authentifizierung — OAuth über Supabase Auth, Verifikation server-seitig (ADR-011).

Ablauf: Das Frontend führt den OAuth-Flow (GitHub/Google, PKCE) gegen Supabase Auth
aus und schickt das resultierende Access-Token (JWT) als ``Authorization: Bearer``.
Das Backend vertraut dem Frontend NICHT — es prüft Signatur, Ablauf, Audience und
Issuer selbst und leitet daraus die User-ID ab, die jedes Notebook besitzt.

Wie überall: Interface (ABC) + austauschbare Implementierung, Komposition in main.py.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

import jwt

from app.errors import AuthenticationError

# Supabase-Access-Tokens eingeloggter Nutzer tragen aud="authenticated".
# Der anon-/service-Key ist ebenfalls ein JWT, aber ohne diese Audience → abgelehnt.
SUPABASE_AUDIENCE = "authenticated"
# Asymmetrische Supabase-Signing-Keys (Standard für neue Projekte) — über JWKS.
ASYMMETRIC_ALGORITHMS = ["ES256", "RS256"]


@dataclass(frozen=True)
class AuthUser:
    """Der aufrufende Nutzer. ``id=None`` heißt: Auth ist aus (Single-User-Demo)."""

    id: str | None
    email: str | None = None
    name: str | None = None
    avatar_url: str | None = None


ANONYMOUS = AuthUser(id=None)


class TokenVerifier(ABC):
    @abstractmethod
    def verify(self, token: str) -> AuthUser:
        """Prüft das Token und liefert den Nutzer — wirft AuthenticationError."""


class SupabaseJwtVerifier(TokenVerifier):
    """Verifiziert Supabase-Access-Tokens.

    Zwei Modi, weil Supabase beide anbietet:
    - ``jwt_secret`` gesetzt → Legacy-HS256 (Shared Secret aus den Projekt-Settings)
    - sonst → asymmetrisch (ES256/RS256), Public Keys aus dem JWKS-Endpoint des
      Projekts (gecacht; kein Secret im Backend nötig)
    """

    def __init__(
        self,
        *,
        supabase_url: str,
        jwt_secret: str | None = None,
        audience: str = SUPABASE_AUDIENCE,
        jwks_client: Any | None = None,
        leeway_seconds: int = 30,
    ) -> None:
        base = supabase_url.rstrip("/")
        self._issuer = f"{base}/auth/v1"
        self._audience = audience
        self._secret = jwt_secret or None
        self._leeway = leeway_seconds
        self._jwks = jwks_client
        if self._secret is None and self._jwks is None:
            self._jwks = jwt.PyJWKClient(
                f"{self._issuer}/.well-known/jwks.json", cache_keys=True, lifespan=600
            )

    def verify(self, token: str) -> AuthUser:
        try:
            if self._secret is not None:
                key: Any = self._secret
                algorithms = ["HS256"]
            else:
                key = self._jwks.get_signing_key_from_jwt(token).key
                algorithms = ASYMMETRIC_ALGORITHMS
            claims = jwt.decode(
                token,
                key,
                algorithms=algorithms,
                audience=self._audience,
                issuer=self._issuer,
                leeway=self._leeway,
                options={"require": ["exp", "sub", "aud", "iss"]},
            )
        except jwt.ExpiredSignatureError as exc:
            raise AuthenticationError("Sitzung abgelaufen — bitte neu anmelden.") from exc
        except jwt.PyJWTError as exc:
            raise AuthenticationError("Ungültiges Zugangstoken.") from exc

        if claims.get("role") not in (None, SUPABASE_AUDIENCE):
            raise AuthenticationError("Token gehört zu keinem angemeldeten Nutzer.")
        metadata = claims.get("user_metadata") or {}
        return AuthUser(
            id=str(claims["sub"]),
            email=claims.get("email"),
            name=metadata.get("full_name") or metadata.get("name") or metadata.get("user_name"),
            avatar_url=metadata.get("avatar_url"),
        )

