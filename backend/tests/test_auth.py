import pytest
from sqlalchemy import select, update

from app.models import AccessToken, User

PERSON = {
    "email": "asha@example.com",
    "password": "correct-horse",
    "address": "12 MG Road",
    "city": "Bengaluru",
    "diet": "veg",
    "allergens": ["peanuts"],
    "budget": 500,
}
EVAL = {"diet": "veg", "allergens": ["peanut"], "city": "Pune", "budget": 500}


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def profile(client, token):
    return client.get("/api/profile", headers=bearer(token))


def test_sign_up_log_in_and_read_profile(client):
    assert client.post("/api/auth/signup", json=PERSON).status_code == 201
    login = client.post(
        "/api/auth/login", json={"email": "ASHA@example.com", "password": "correct-horse"}
    )
    assert login.status_code == 200
    data = profile(client, login.json()["token"]).json()
    assert data["diet"] == "veg"
    assert data["allergens"] == ["peanut"]
    assert "password_hash" not in data


def test_duplicate_email_is_refused(client):
    client.post("/api/auth/signup", json=PERSON)
    assert client.post("/api/auth/signup", json=PERSON).status_code == 409


@pytest.mark.parametrize("email", ["asha@example.com", "nobody@example.com"])
def test_bad_login_gives_the_same_answer(client, email):
    client.post("/api/auth/signup", json=PERSON)
    reply = client.post("/api/auth/login", json={"email": email, "password": "wrong-pass"})
    assert reply.status_code == 401
    assert reply.json()["detail"] == "Wrong email or password"


def test_login_attempts_are_limited(client):
    body = {"email": "asha@example.com", "password": "wrong-pass"}
    replies = [client.post("/api/auth/login", json=body).status_code for _ in range(11)]
    assert replies == [401] * 10 + [429]


def test_eval_token_matches_the_contract(client):
    reply = client.post("/api/eval/token", json=EVAL)
    assert reply.status_code == 200
    assert list(reply.json()) == ["token"]
    data = profile(client, reply.json()["token"]).json()
    assert (data["diet"], data["city"], data["budget"]) == ("veg", "Pune", 500)


@pytest.mark.parametrize("diet", ["veg", "jain", "eggetarian", "nonveg"])
def test_eval_token_accepts_every_diet(client, diet):
    assert client.post("/api/eval/token", json={**EVAL, "diet": diet}).status_code == 200


def test_each_eval_call_creates_a_new_user(client, sessions):
    tokens = {client.post("/api/eval/token", json=EVAL).json()["token"] for _ in range(2)}
    with sessions() as db:
        assert len(tokens) == 2
        assert len(db.scalars(select(User)).all()) == 2


@pytest.mark.parametrize(
    "change",
    [{"diet": "keto"}, {"allergens": ["moon dust"]}, {"city": "Paris"}, {"budget": -5}],
)
def test_bad_profile_is_refused(client, change):
    assert client.post("/api/eval/token", json={**EVAL, **change}).status_code == 422


def test_profile_update_only_changes_your_own(client):
    a = client.post("/api/eval/token", json=EVAL).json()["token"]
    b = client.post("/api/eval/token", json=EVAL).json()["token"]
    changed = {**EVAL, "allergens": ["soy"], "address": "5 FC Road"}
    assert client.put("/api/profile", json=changed, headers=bearer(a)).status_code == 200
    assert profile(client, a).json()["allergens"] == ["soy"]
    assert profile(client, b).json()["allergens"] == ["peanut"]


def test_missing_wrong_and_expired_tokens_are_refused(client, sessions):
    assert client.get("/api/profile").status_code == 401
    assert profile(client, "twg_wrong").status_code == 401
    token = client.post("/api/eval/token", json=EVAL).json()["token"]
    with sessions() as db:
        db.execute(update(AccessToken).values(expires_at=0))
        db.commit()
    assert profile(client, token).status_code == 401


def test_secrets_are_not_stored_as_plain_text(client, sessions):
    token = client.post("/api/auth/signup", json=PERSON).json()["token"]
    with sessions() as db:
        assert db.scalar(select(AccessToken)).token_hash != token
        assert PERSON["password"] not in db.scalar(select(User)).password_hash