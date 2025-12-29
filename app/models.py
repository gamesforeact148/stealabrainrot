import secrets
from datetime import datetime

from sqlalchemy import Boolean, Column, DateTime, Integer, String

from .db import Base


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String, unique=True, nullable=False, index=True)
    hashed_password = Column(String, nullable=False)
    role = Column(String, default="user")
    workspace_token = Column(String, unique=True, default=lambda: secrets.token_urlsafe(10))
    test_mode_enabled = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.utcnow)
