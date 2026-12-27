import uuid

import jwt
import pytest
from pydantic import ValidationError

from app.config import Settings
from app.core.auth import create_token, hash_password, password_matches, user_id_from_token

SECRET = "s" * 40


def test_password_hash_verifies_only_the_right_password():
    stored = hash_password("correct horse")
    assert "correct horse" not in stored
    assert password_matches("correct horse", stored)
    assert not password_matches("wrong", stored)
    assert not password_matches("no user has this password", None)


def test_token_round_trip():
    user_id = uuid.uuid4()
    assert user_id_from_token(create_token(user_id, SECRET, 5), SECRET) == user_id


@pytest.mark.parametrize(
    "token",
    [
        create_token(uuid.uuid4(), SECRET, -1),  # expired
        create_token(uuid.uuid4(), "x" * 40, 5),  # signed with another secret
        jwt.encode({"sub": str(uuid.uuid4())}, SECRET, algorithm="HS256"),  # never expires
        jwt.encode({"sub": str(uuid.uuid4()), "iat": 0, "exp": 2**33}, "", algorithm="none"),
        "not-a-token",
    ],
)
def test_untrustworthy_tokens_are_rejected(token):
    assert user_id_from_token(token, SECRET) is None


@pytest.mark.parametrize("secret", ["short", "change-me-to-a-long-random-string"])
def test_weak_secrets_are_refused(secret):
    with pytest.raises(ValidationError, match="JWT_SECRET"):
        Settings(_env_file=None, database_url="x", jwt_secret=secret)
