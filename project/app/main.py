from contextlib import asynccontextmanager
from datetime import datetime, timezone
import logging
import os
from pathlib import Path
import re

from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Query, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.gzip import GZipMiddleware

from app.auth import (
    SESSION_DURATION,
    accessible_department,
    bootstrap_admin,
    create_session,
    get_current_session,
    hash_password,
    require_admin,
    verify_password,
)
from app.bills import router as bill_router
from app.credits import router as credit_router
from app.emissions import router as emissions_router
from app.marketplace import router as marketplace_router
from app.marketplace_payments import router as marketplace_payments_router
from app.reports import router as reports_router
from app.support import router as support_router
from app.database import CreditAccount, Department, User, UserSession, get_db, get_session_factory
from app.migrations import initialize_database
from app.mail import send_welcome_email
from app.schemas import (
    CreateDepartmentRequest, CreateUserRequest, DepartmentResponse,
    LoginRequest, RegisterRequest, TokenResponse, UserResponse,
)

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        factory = get_session_factory()
        initialize_database(factory.kw["bind"])
        with factory() as db:
            bootstrap_admin(db)
    except Exception as error:
        configured = bool(os.getenv("NEON_DATABASE_URL") or os.getenv("DATABASE_URL"))
        logger.exception("Startup failed (database URL configured: %s)", configured)
        if not configured:
            raise RuntimeError(
                "Database configuration is missing. In Docker Desktop, add "
                "NEON_DATABASE_URL to the container environment, or start with "
                "docker compose up --build so Docker reads project/.env."
            ) from error
        raise RuntimeError(
            "Could not connect to the configured PostgreSQL database. Check that "
            "NEON_DATABASE_URL is complete, has sslmode=require for Neon, and is "
            "available from this container."
        ) from error
    yield


app = FastAPI(title="Department accounts and credits API", lifespan=lifespan)
frontend_origin = os.getenv("ATMOS_FRONTEND_ORIGIN", "").strip().rstrip("/")
if frontend_origin:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[frontend_origin],
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )
app.include_router(credit_router)
app.include_router(bill_router)
app.include_router(emissions_router)
app.include_router(reports_router)
app.include_router(support_router)
app.include_router(marketplace_payments_router)
app.include_router(marketplace_router)


@app.middleware("http")
async def api_prefix_bridge(request, call_next):
    """Match the production SPA's /api URLs to the existing FastAPI routes.

    Vite removes /api while proxying locally. In the single-container Docker
    deployment there is no Vite proxy, so remove that prefix before routing.
    """
    path = request.scope["path"]
    if path == "/api":
        request.scope["path"] = "/"
        request.scope["raw_path"] = b"/"
    elif path.startswith("/api/"):
        bridged_path = path[4:]
        request.scope["path"] = bridged_path
        raw_path = request.scope.get("raw_path", b"")
        request.scope["raw_path"] = raw_path[4:] if raw_path.startswith(b"/api/") else bridged_path.encode()
    return await call_next(request)


@app.get("/health", include_in_schema=False)
def health() -> dict[str, str]:
    """Lightweight Render health check; database setup runs during startup."""
    return {"status": "ok"}


@app.post("/auth/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, background_tasks: BackgroundTasks, db: Session = Depends(get_db)) -> User:
    """Sign up as a workspace owner or an independent land-credit seller."""
    email = str(payload.email).lower()
    if db.scalar(select(User.user_id).where(func.lower(User.email) == email)) is not None:
        raise HTTPException(status_code=409, detail="Email already registered")
    try:
        user = User(
            department_id=None, name=payload.name, email=email,
            role=payload.role, password_hash=hash_password(payload.password),
        )
        db.add(user)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="Email already registered") from None
    db.refresh(user)
    # SMTP must not delay account creation, particularly on serverless/cloud
    # networks where a connection can take several seconds to establish.
    if user.role == "admin":
        background_tasks.add_task(send_welcome_email, user.name, user.email)
    return user


@app.post("/auth/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    user = db.scalar(select(User).where(func.lower(User.email) == str(payload.email).lower()))
    if user is None or not user.is_active or not verify_password(user.password_hash, payload.password):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")
    token = create_session(db, user)
    return TokenResponse(access_token=token, expires_in=int(SESSION_DURATION.total_seconds()))


@app.post("/auth/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(
    current: tuple[User, UserSession] = Depends(get_current_session),
    db: Session = Depends(get_db),
) -> None:
    _, session = current
    session.revoked_at = datetime.now(timezone.utc)
    db.commit()


@app.get("/users/me", response_model=UserResponse)
def me(current: tuple[User, UserSession] = Depends(get_current_session)) -> User:
    return current[0]


@app.post("/admin/users", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def create_user(
    payload: CreateUserRequest,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
) -> User:
    department_id = payload.department_id or admin.department_id
    if department_id is None:
        raise HTTPException(status_code=400, detail="Create a department before adding users")
    accessible_department(db, admin, department_id)
    email = str(payload.email).lower()
    if db.scalar(select(User.user_id).where(func.lower(User.email) == email)) is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered")
    user = User(
        department_id=department_id,
        name=payload.name,
        email=email,
        role=payload.role,
        password_hash=hash_password(payload.password),
        is_active=True,
        created_at=datetime.now(timezone.utc),
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered") from None
    db.refresh(user)
    return user


@app.get("/admin/users", response_model=list[UserResponse])
def list_users(
    department_id: int | None = Query(default=None, gt=0),
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
) -> list[User]:
    target = department_id or admin.department_id
    if target is None:
        raise HTTPException(status_code=400, detail="Create a department before listing users")
    accessible_department(db, admin, target)
    return list(db.scalars(select(User).where(User.department_id == target, User.is_active.is_(True)).order_by(User.user_id)))


@app.delete("/admin/users/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_user(
    user_id: int,
    department_id: int | None = Query(default=None, gt=0),
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
) -> None:
    target = department_id or admin.department_id
    if target is None:
        raise HTTPException(status_code=400, detail="Create a department before managing users")
    department = accessible_department(db, admin, target)
    user = db.scalar(select(User).where(User.user_id == user_id, User.department_id == target))
    if user is None:
        raise HTTPException(status_code=404, detail="Team member not found in this department")
    if user.role not in ("data_officer", "compliance_manager") or user.user_id in (admin.user_id, department.owner_id):
        raise HTTPException(status_code=403, detail="Only staff members can be removed")
    # Preserve the uploader and actor references in bills and credit records.
    user.is_active = False
    db.execute(update(UserSession).where(
        UserSession.user_id == user_id, UserSession.revoked_at.is_(None),
    ).values(revoked_at=datetime.now(timezone.utc)))
    db.commit()


@app.post("/admin/departments", response_model=DepartmentResponse, status_code=status.HTTP_201_CREATED)
def create_department(
    payload: CreateDepartmentRequest,
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
) -> Department:
    home = db.get(Department, admin.department_id) if admin.department_id is not None else None
    if admin.department_id is not None and (home is None or home.owner_id != admin.user_id):
        raise HTTPException(status_code=403, detail="Only a department owner can create departments")
    if db.scalar(select(Department.id).where(
        Department.owner_id == admin.user_id,
        func.lower(Department.name) == payload.name.lower(),
    )):
        raise HTTPException(status_code=409, detail="You already have a department with this name")
    try:
        department = Department(name=payload.name, owner_id=admin.user_id)
        db.add(department)
        db.flush()
        db.add(CreditAccount(department_id=department.id, balance=0))
        if admin.department_id is None:
            admin.department_id = department.id
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="You already have a department with this name") from None
    db.refresh(department)
    return department


@app.get("/admin/departments", response_model=list[DepartmentResponse])
def list_departments(
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
) -> list[Department]:
    return list(db.scalars(
        select(Department)
        .where(or_(Department.id == admin.department_id, Department.owner_id == admin.user_id))
        .order_by(Department.id)
    ))


class SinglePageAppFiles(StaticFiles):
    """Serve Vite assets and let client-side routes resolve to index.html."""

    fingerprinted_asset = re.compile(r"assets/[^/]+-[A-Za-z0-9_-]{8}\.[^/]+")

    async def get_response(self, path: str, scope: dict):
        try:
            response = await super().get_response(path, scope)
        except StarletteHTTPException as error:
            if error.status_code != status.HTTP_404_NOT_FOUND or path.startswith("assets/"):
                raise
            response = await super().get_response("index.html", scope)
            path = "index.html"
        # Revalidate HTML so it picks up each deployment's new asset URLs.
        response.headers["Cache-Control"] = (
            "public, max-age=31536000, immutable"
            if self.fingerprinted_asset.fullmatch(path)
            else "no-cache"
        )
        return response


# The Docker image builds the Vite app into this directory. Keeping this mount
# last ensures every API route above remains handled by FastAPI first.
frontend_dist = Path(__file__).resolve().parent.parent / "frontend" / "dist"
if frontend_dist.is_dir():
    frontend = SinglePageAppFiles(directory=frontend_dist, html=True)
    app.mount("/", GZipMiddleware(frontend, minimum_size=1024, compresslevel=5), name="frontend")
