"""HTTP API.

Rules the tests pin down:
- a session belongs to one tenant; any request naming another tenant gets 403;
- users are created only by an admin of the same tenant (there is no public sign-up);
- roles decide which report fields are visible; asking for a hidden field gets 403;
- login and password reset never reveal whether an email has an account;
- a password reset is single-use, expires, and signs out every session.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response, status

from . import export, reports, security
from .clock import Clock, SystemClock, stamp
from .db import Database
from .mailer import Mailer, Message, OutboxMailer
from .policy import can_manage_users, visible_fields
from .schemas import ExportRequest, ForgotIn, LoginIn, ReportRequest, ResetIn, UserCreate

SESSION_TTL = timedelta(hours=8)
RESET_TTL = timedelta(minutes=30)
LOCKOUT_WINDOW = timedelta(minutes=15)
LOCKOUT_LIMIT = 5

GENERIC_LOGIN_ERROR = "invalid email or password"
GENERIC_FORGOT_REPLY = "If an account exists for that email, a reset link has been sent."
GENERIC_RESET_ERROR = "reset link is invalid or has expired"


@dataclass(frozen=True)
class CurrentUser:
    id: int
    tenant_id: str
    email: str
    roles: tuple[str, ...]


@dataclass
class Services:
    db: Database
    clock: Clock
    mailer: Mailer
    password_iterations: int


def _services(request: Request) -> Services:
    return request.app.state.services


ServicesDep = Annotated[Services, Depends(_services)]


def _unauthorized(detail: str = "not signed in") -> HTTPException:
    return HTTPException(
        status.HTTP_401_UNAUTHORIZED, detail, headers={"WWW-Authenticate": "Bearer"}
    )


def _bearer(authorization: str | None) -> str:
    if not authorization:
        raise _unauthorized()
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise _unauthorized()
    return token


def current_user(
    svc: ServicesDep, authorization: Annotated[str | None, Header()] = None
) -> CurrentUser:
    token_hash = security.digest(_bearer(authorization))
    row = svc.db.one(
        "SELECT u.id, u.tenant_id, u.email, u.roles FROM sessions s "
        "JOIN users u ON u.id = s.user_id "
        "WHERE s.token_hash = ? AND s.revoked = 0 AND s.expires_at > ?",
        (token_hash, stamp(svc.clock.now())),
    )
    if row is None:
        raise _unauthorized("session expired or invalid")
    return CurrentUser(row["id"], row["tenant_id"], row["email"], tuple(row["roles"].split(",")))


UserDep = Annotated[CurrentUser, Depends(current_user)]


def require_admin(user: UserDep) -> CurrentUser:
    if not can_manage_users(user.roles):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "admin role required")
    return user


AdminDep = Annotated[CurrentUser, Depends(require_admin)]


def _same_tenant(user: CurrentUser, requested: str | None) -> None:
    if requested is not None and requested != user.tenant_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "cross-tenant access denied")


def _report_fields(user: CurrentUser, requested: list[str] | None) -> tuple[str, ...]:
    allowed = visible_fields(user.roles)
    if requested is None:
        return allowed
    forbidden = [f for f in requested if f not in allowed]
    if forbidden:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            {"message": "your role cannot view these fields", "forbidden_fields": forbidden},
        )
    return tuple(requested)


def _revoke_sessions(db: Database, user_id: int) -> None:
    db.execute("UPDATE sessions SET revoked = 1 WHERE user_id = ?", (user_id,))


def create_app(
    db: Database | None = None,
    clock: Clock | None = None,
    mailer: Mailer | None = None,
    password_iterations: int = security.DEFAULT_ITERATIONS,
) -> FastAPI:
    app = FastAPI(title="Tenant Report API", version="1.0.0")
    app.state.services = Services(
        db or Database(), clock or SystemClock(), mailer or OutboxMailer(), password_iterations
    )

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    # ---------------------------------------------------------------- auth
    @app.post("/auth/login")
    def login(body: LoginIn, svc: ServicesDep) -> dict[str, Any]:
        email = body.email.strip().lower()
        now = svc.clock.now()
        recent = svc.db.one(
            "SELECT COUNT(*) AS n FROM failed_logins WHERE email = ? AND failed_at > ?",
            (email, stamp(now - LOCKOUT_WINDOW)),
        )
        if recent and recent["n"] >= LOCKOUT_LIMIT:
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "too many failed attempts")

        row = svc.db.one("SELECT id, password_hash FROM users WHERE email = ?", (email,))
        if row is None or not security.verify_password(body.password, row["password_hash"]):
            svc.db.execute(
                "INSERT INTO failed_logins (email, failed_at) VALUES (?, ?)", (email, stamp(now))
            )
            raise _unauthorized(GENERIC_LOGIN_ERROR)

        svc.db.execute("DELETE FROM failed_logins WHERE email = ?", (email,))
        raw, token_hash = security.new_token()
        expires = now + SESSION_TTL
        svc.db.execute(
            "INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (?, ?, ?)",
            (token_hash, row["id"], stamp(expires)),
        )
        return {"access_token": raw, "token_type": "bearer", "expires_at": stamp(expires)}

    @app.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
    def logout(
        svc: ServicesDep, _: UserDep, authorization: Annotated[str | None, Header()] = None
    ) -> Response:
        svc.db.execute(
            "UPDATE sessions SET revoked = 1 WHERE token_hash = ?",
            (security.digest(_bearer(authorization)),),
        )
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @app.get("/me")
    def me(user: UserDep) -> dict[str, Any]:
        return {
            "id": user.id,
            "email": user.email,
            "tenant_id": user.tenant_id,
            "roles": list(user.roles),
            "visible_fields": list(visible_fields(user.roles)),
        }

    @app.post("/auth/password/forgot", status_code=status.HTTP_202_ACCEPTED)
    def forgot_password(body: ForgotIn, svc: ServicesDep) -> dict[str, str]:
        email = body.email.strip().lower()
        row = svc.db.one("SELECT id FROM users WHERE email = ?", (email,))
        if row is not None:
            raw, token_hash = security.new_token()
            with svc.db.transaction():
                # Only the newest link works.
                svc.db.execute(
                    "UPDATE reset_tokens SET used = 1 WHERE user_id = ? AND used = 0", (row["id"],)
                )
                svc.db.execute(
                    "INSERT INTO reset_tokens (token_hash, user_id, expires_at) VALUES (?, ?, ?)",
                    (token_hash, row["id"], stamp(svc.clock.now() + RESET_TTL)),
                )
            svc.mailer.send(
                Message(
                    to=email,
                    subject="Reset your password",
                    body=f"Use this code within 30 minutes: {raw}",
                )
            )
        return {"detail": GENERIC_FORGOT_REPLY}

    @app.post("/auth/password/reset", status_code=status.HTTP_204_NO_CONTENT)
    def reset_password(body: ResetIn, svc: ServicesDep) -> Response:
        token_hash = security.digest(body.token)
        new_hash = security.hash_password(body.new_password, svc.password_iterations)
        with svc.db.transaction():
            row = svc.db.one(
                "SELECT user_id FROM reset_tokens "
                "WHERE token_hash = ? AND used = 0 AND expires_at > ?",
                (token_hash, stamp(svc.clock.now())),
            )
            if row is None:
                raise HTTPException(status.HTTP_400_BAD_REQUEST, GENERIC_RESET_ERROR)
            svc.db.execute("UPDATE reset_tokens SET used = 1 WHERE token_hash = ?", (token_hash,))
            svc.db.execute(
                "UPDATE users SET password_hash = ? WHERE id = ?", (new_hash, row["user_id"])
            )
            _revoke_sessions(svc.db, row["user_id"])
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    # --------------------------------------------------------------- users
    @app.post("/users", status_code=status.HTTP_201_CREATED)
    def create_user(body: UserCreate, svc: ServicesDep, admin: AdminDep) -> dict[str, Any]:
        _same_tenant(admin, body.tenant_id)
        if svc.db.one("SELECT 1 FROM users WHERE email = ?", (body.email,)):
            raise HTTPException(status.HTTP_409_CONFLICT, "email already registered")
        user_id = svc.db.execute(
            "INSERT INTO users (tenant_id, email, password_hash, roles) VALUES (?, ?, ?, ?)",
            (
                admin.tenant_id,
                body.email,
                security.hash_password(body.password, svc.password_iterations),
                ",".join(body.roles),
            ),
        )
        return {
            "id": user_id,
            "email": body.email,
            "tenant_id": admin.tenant_id,
            "roles": body.roles,
        }

    @app.get("/users")
    def list_users(svc: ServicesDep, admin: AdminDep) -> list[dict[str, Any]]:
        rows = svc.db.all(
            "SELECT id, email, roles FROM users WHERE tenant_id = ? ORDER BY id", (admin.tenant_id,)
        )
        return [{"id": r["id"], "email": r["email"], "roles": r["roles"].split(",")} for r in rows]

    @app.delete("/users/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
    def delete_user(user_id: int, svc: ServicesDep, admin: AdminDep) -> Response:
        if user_id == admin.id:
            raise HTTPException(status.HTTP_409_CONFLICT, "you cannot delete your own account")
        # Another tenant's user is reported as missing, so ids from other tenants leak nothing.
        deleted = svc.db.rowcount(
            "DELETE FROM users WHERE id = ? AND tenant_id = ?", (user_id, admin.tenant_id)
        )
        if not deleted:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "user not found")
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    # ------------------------------------------------------------- reports
    @app.post("/reports/preview")
    def preview(body: ReportRequest, svc: ServicesDep, user: UserDep) -> dict[str, Any]:
        _same_tenant(user, body.tenant_id)
        fields = _report_fields(user, body.fields)
        rows = reports.build_rows(svc.db, user.tenant_id, body.start, body.end, fields)
        return {
            "tenant_id": user.tenant_id,
            "start": body.start.isoformat(),
            "end": body.end.isoformat(),
            "fields": list(fields),
            "row_count": len(rows),
            "totals": reports.totals(rows, fields),
            "rows": reports.present(rows[: reports.PREVIEW_LIMIT]),
        }

    @app.post("/reports/export")
    def export_report(body: ExportRequest, svc: ServicesDep, user: UserDep) -> Response:
        _same_tenant(user, body.tenant_id)
        fields = _report_fields(user, body.fields)
        rows = reports.present(
            reports.build_rows(svc.db, user.tenant_id, body.start, body.end, fields)
        )
        name = f"report_{user.tenant_id}_{body.start}_{body.end}.{body.format}"
        headers = {"Content-Disposition": f'attachment; filename="{name}"'}
        if body.format == "json":
            return Response(
                export.to_json(rows, fields), media_type="application/json", headers=headers
            )
        return Response(
            export.to_csv(rows, fields), media_type="text/csv; charset=utf-8", headers=headers
        )

    return app
