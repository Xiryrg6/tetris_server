import random
import pytest
from fastapi.testclient import TestClient
from fastapi import WebSocket
from unittest.mock import AsyncMock
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.main import app
from app.database import Base, get_db
import app.models as models
from app.security import get_password_hash, verify_password
from app.websocket_mgr import manager

TEST_DATABASE_URL = "sqlite:///:memory:"
test_engine = create_engine(
    TEST_DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)


@pytest.fixture(scope="function")
def db_session():
    Base.metadata.create_all(bind=test_engine)
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()
        Base.metadata.drop_all(bind=test_engine)


@pytest.fixture(scope="function")
def client(db_session):
    def override_get_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()


# ТЕСТИРОВАНИЕ МОДУЛЯ БЕЗОПАСНОСТИ

def test_password_hashing():
    password = "SecretPassword123"
    pwd_hash = get_password_hash(password)

    assert pwd_hash != password
    assert verify_password(password, pwd_hash) is True
    assert verify_password("WrongPassword", pwd_hash) is False


# РЕГИСТРАЦИЯ И АВТОРИЗАЦИЯ

def test_register_and_login(client):
    res_reg = client.post("/api/register", json={"username": "player1", "password": "pass123"})
    assert res_reg.status_code == 201
    assert res_reg.json()["status"] == "success"

    res_dup = client.post("/api/register", json={"username": "player1", "password": "pass123"})
    assert res_dup.status_code == 400

    res_auth = client.post("/api/auth", json={"username": "player1", "password": "pass123"})
    assert res_auth.status_code == 200
    data = res_auth.json()
    assert data["username"] == "player1"
    assert data["elo_rating"] == 1000
    assert data["settings"] == {"das": 10, "arr": 2, "block_skin": "default"}

    res_bad = client.post("/api/auth", json={"username": "player1", "password": "wrong"})
    assert res_bad.status_code == 401


# НАСТРОЙКА ПАРАМЕТРОВ УПРАВЛЕНИЯ

def test_update_user_settings(client):
    client.post("/api/register", json={"username": "pro_gamer", "password": "123"})
    user_id = client.post("/api/auth", json={"username": "pro_gamer", "password": "123"}).json()["id"]

    res_put = client.put("/api/user/settings", json={
        "user_id": user_id,
        "das": 8,
        "arr": 1,
        "block_skin": "neon"
    })
    assert res_put.status_code == 200

    auth_data = client.post("/api/auth", json={"username": "pro_gamer", "password": "123"}).json()
    assert auth_data["settings"] == {"das": 8, "arr": 1, "block_skin": "neon"}

    res_upd = client.put("/api/user/settings", json={
        "user_id": user_id,
        "das": 6,
        "arr": 0,
        "block_skin": "retro"
    })
    assert res_upd.status_code == 200
    auth_data2 = client.post("/api/auth", json={"username": "pro_gamer", "password": "123"}).json()
    assert auth_data2["settings"]["das"] == 6


# УПРАВЛЕНИЕ ИГРОВЫМ ЛОББИ

def test_lobby_create_and_join(client):
    client.post("/api/register", json={"username": "host_user", "password": "123"})
    client.post("/api/register", json={"username": "guest_user", "password": "123"})

    host_id = client.post("/api/auth", json={"username": "host_user", "password": "123"}).json()["id"]
    guest_id = client.post("/api/auth", json={"username": "guest_user", "password": "123"}).json()["id"]

    res_create = client.post("/api/lobby/create", json={"host_id": host_id})
    assert res_create.status_code == 200
    lobby_data = res_create.json()
    invite_code = lobby_data["invite_code"]
    assert len(invite_code) == 4

    res_self = client.post("/api/lobby/join", params={"invite_code": invite_code, "player_id": host_id})
    assert res_self.status_code == 400

    res_join = client.post("/api/lobby/join", params={"invite_code": invite_code, "player_id": guest_id})
    assert res_join.status_code == 200
    assert res_join.json()["room_id"] == lobby_data["room_id"]

    res_full = client.post("/api/lobby/join", params={"invite_code": invite_code, "player_id": guest_id})
    assert res_full.status_code == 404


# ТАБЛИЦА ЛИДЕРОВ

def test_leaderboard_sorting(client, db_session):
    u1 = models.User(username="low", password_hash="h", elo_rating=900)
    u2 = models.User(username="top", password_hash="h", elo_rating=1500)
    u3 = models.User(username="mid", password_hash="h", elo_rating=1150)
    db_session.add_all([u1, u2, u3])
    db_session.commit()

    res = client.get("/api/leaderboard")
    assert res.status_code == 200
    leaders = res.json()
    assert [u["username"] for u in leaders] == ["top", "mid", "low"]


# WEBSOCKET СИНХРОНИЗАЦИЯ И МУСОРНЫЕ ЛИНИИ

@pytest.mark.asyncio
async def test_garbage_attack_and_logging():
    room_id = "test-garbage-room"
    ws_host = AsyncMock(spec=WebSocket)
    ws_opp = AsyncMock(spec=WebSocket)

    manager.active_rooms[room_id] = [ws_host, ws_opp]
    manager.match_logs[room_id] = []
    random.seed(42)

    await manager.handle_garbage_attack(room_id=room_id, lines_cleared=4, sender_ws=ws_opp)

    assert ws_host.send_json.called is True
    packet = ws_host.send_json.call_args[0][0]
    assert packet["action"] == "receive_garbage"
    assert packet["count"] == 4
    assert 0 <= packet["hole_column"] <= 9

    assert len(manager.match_logs[room_id]) == 1
    log_entry = manager.match_logs[room_id][0]
    assert log_entry["sender"] == "opponent"
    assert log_entry["data"]["hole_column"] == packet["hole_column"]

    del manager.active_rooms[room_id]
    del manager.match_logs[room_id]


# ЗАВЕРШЕНИЕ МАТЧА, ELO, ИСТОРИЯ МАТЧЕЙ И РЕПЛЕИ

@pytest.mark.asyncio
async def test_full_match_lifecycle_history_and_replay(client, db_session):
    p1 = models.User(username="alice", password_hash="h1", elo_rating=1000)
    p2 = models.User(username="bob", password_hash="h2", elo_rating=1000)
    db_session.add_all([p1, p2])
    db_session.commit()

    room_id = "match-lifecycle-room"
    room = models.GameRoom(room_id=room_id, invite_code="7777", host_id=p1.id, opponent_id=p2.id, status="playing")
    db_session.add(room)
    db_session.commit()

    ws_host = AsyncMock(spec=WebSocket)
    ws_opp = AsyncMock(spec=WebSocket)
    await manager.connect(room_id, ws_host)
    await manager.connect(room_id, ws_opp)

    manager.log_event(room_id, {"player_action": "match_start"}, sender_ws=ws_host)
    manager.log_event(room_id, {"player_action": "move", "data": {"piece": "I", "x": 3}}, sender_ws=ws_opp)

    await manager.save_and_close_match(room_id=room_id, loser_ws=ws_host, db=db_session, reason="Top out")

    db_session.refresh(p1)
    db_session.refresh(p2)
    assert p2.elo_rating == 1025
    assert p1.elo_rating == 975

    # История матчей конкретного игрока
    res_history = client.get(f"/api/users/{p1.id}/matches")
    assert res_history.status_code == 200
    history_list = res_history.json()
    assert len(history_list) == 1
    match_id = history_list[0]["id"]
    assert history_list[0]["winner_id"] == p2.id

    # Выгрузка полного реплея
    res_replay = client.get(f"/api/matches/{match_id}/replay")
    assert res_replay.status_code == 200
    replay_data = res_replay.json()
    assert replay_data["winner_id"] == p2.id
    assert len(replay_data["game_log"]) == 3
    assert replay_data["game_log"][0]["sender"] == "host"
    assert replay_data["game_log"][1]["sender"] == "opponent"
    assert replay_data["game_log"][2]["player_action"] == "match_finished"


# СЦЕНАРИЙ ДИСКОННЕКТА

@pytest.mark.asyncio
async def test_disconnect_victory_assignment(db_session):
    p1 = models.User(username="rage_quitter", password_hash="h1", elo_rating=1000)
    p2 = models.User(username="patient_player", password_hash="h2", elo_rating=1000)
    db_session.add_all([p1, p2])
    db_session.commit()
    room_id = "disconnect-room"
    room = models.GameRoom(room_id=room_id, invite_code="8888", host_id=p1.id, opponent_id=p2.id, status="playing")
    db_session.add(room)
    db_session.commit()
    ws_host = AsyncMock(spec=WebSocket)
    ws_opp = AsyncMock(spec=WebSocket)
    await manager.connect(room_id, ws_host)
    await manager.connect(room_id, ws_opp)
    await manager.save_and_close_match(room_id=room_id, loser_ws=ws_host, db=db_session, reason="Opponent disconnected")
    saved_match = db_session.query(models.MatchHistory).first()
    assert saved_match.winner_id == p2.id