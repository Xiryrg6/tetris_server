# app/models.py
from sqlalchemy import Column, Integer, String, ForeignKey, DateTime, JSON
from sqlalchemy.orm import relationship
from app.database import Base
import datetime

class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, unique=True, index=True, nullable=False)
    password_hash = Column(String, nullable=False)
    elo_rating = Column(Integer, default=1000)
    matches_as_player1 = relationship("MatchHistory", foreign_keys="MatchHistory.player1_id")
    matches_as_player2 = relationship("MatchHistory", foreign_keys="MatchHistory.player2_id")
    settings = relationship("UserSettings", back_populates="user", uselist=False)


class MatchHistory(Base):
    __tablename__ = "match_history"

    id = Column(Integer, primary_key=True, index=True)
    player1_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    player2_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    winner_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    played_at = Column(DateTime, default=datetime.datetime.utcnow)
    game_log = Column(JSON, nullable=True)


class UserSettings(Base):
    __tablename__ = "user_settings"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), unique=True, nullable=False)
    das = Column(Integer, default=10)
    arr = Column(Integer, default=2)
    block_skin = Column(String, default="default")
    user = relationship("User", back_populates="settings")


class GameRoom(Base):
    __tablename__ = "game_rooms"

    id = Column(Integer, primary_key=True, index=True)
    room_id = Column(String, unique=True, index=True, nullable=False)
    invite_code = Column(String, unique=True, index=True, nullable=False)
    host_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    opponent_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    status = Column(String, default="waiting")
    created_at = Column(DateTime, default=datetime.datetime.utcnow)
