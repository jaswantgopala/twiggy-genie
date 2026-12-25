"""Twiggy API."""
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.auth import (
    CurrentUser,
    create_token,
    eval_limiter,
    hash_password,
    login_limiter,
    password_matches,
)
from app.db import Base, Db, engine
from app.genie import add_genie
from app.groups import router as groups_router
from app.mcp_server import make_mcp_app, mcp
from app.models import User
from app.schemas import (
    CITY_CENTRES,
    EvalProfile,
    Login,
    ProfileOut,
    ProfileUpdate,
    SignUp,
    TokenOut,
)
from app.shop import add_shop


@asynccontextmanager
async def lifespan(_: FastAPI):
    Base.metadata.create_all(engine)
    async with mcp.session_manager.run():
        yield


app = FastAPI(title="Twiggy API", lifespan=lifespan)
# The web page is on another address. This is safe because we use tokens, not cookies.
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
add_shop(app)
app.include_router(groups_router)
mcp_app = make_mcp_app()
app.add_route("/mcp", mcp_app)
add_genie(app, mcp_app)


def apply_profile(user: User, profile: EvalProfile, address: str) -> None:
    user.diet = profile.diet.value
    user.allergens = profile.allergens
    user.budget = profile.budget
    user.address = address
    user.city = profile.city
    # We have no map service, so every address uses its city's midpoint.
    user.lat, user.lng = CITY_CENTRES[profile.city]


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.post("/api/auth/signup", status_code=201)
def sign_up(body: SignUp, db: Db) -> TokenOut:
    user = User(email=body.email.lower(), password_hash=hash_password(body.password))
    apply_profile(user, body, body.address)
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        raise HTTPException(409, "This email already has an account") from None
    token = create_token(db, user)
    db.commit()
    return TokenOut(token=token)


@app.post("/api/auth/login")
def log_in(body: Login, db: Db) -> TokenOut:
    email = body.email.lower()
    login_limiter.check(email)
    user = db.scalar(select(User).where(User.email == email))
    if not password_matches(user, body.password):
        raise HTTPException(401, "Wrong email or password")
    token = create_token(db, user)
    db.commit()
    return TokenOut(token=token)


@app.get("/api/profile")
def get_profile(user: CurrentUser) -> ProfileOut:
    return ProfileOut.model_validate(user)


@app.put("/api/profile")
def update_profile(body: ProfileUpdate, user: CurrentUser, db: Db) -> ProfileOut:
    apply_profile(user, body, body.address)
    db.commit()
    return ProfileOut.model_validate(user)


@app.post("/api/eval/token")
def eval_token(body: EvalProfile, request: Request, db: Db) -> TokenOut:
    """Create a fresh test user with this profile and return their token."""
    eval_limiter.check(request.client.host if request.client else "unknown")
    user = User()
    apply_profile(user, body, f"Test address, central {body.city}")
    db.add(user)
    token = create_token(db, user)
    db.commit()
    return TokenOut(token=token)