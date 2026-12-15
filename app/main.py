import uvicorn
import uuid
import random
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Depends, HTTPException, status
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from typing import List

from app.websocket_mgr import manager
from app.database import engine, Base, get_db
import app.models as models
import app.schemas as schemas
from app.security import get_password_hash, verify_password

Base.metadata.create_all(bind=engine)

app = FastAPI(title="Tetris Versus Game Server API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# АВТОРИЗАЦИЯ И ТАБЛИЦА ЛИДЕРОВ

@app.post("/api/register", status_code=status.HTTP_201_CREATED, tags=["Auth"])
def register_user(user_data: schemas.UserAuth, db: Session = Depends(get_db)):
    db_user = db.query(models.User).filter(models.User.username == user_data.username).first()
    if db_user:
        raise HTTPException(status_code=400, detail="Username already registered")
    
    hashed_password = get_password_hash(user_data.password)
    new_user = models.User(username=user_data.username, password_hash=hashed_password)
    db.add(new_user)
    db.commit()
    return {"status": "success", "message": "User created successfully"}

@app.post("/api/auth", response_model=schemas.TokenResponse, tags=["Auth"])
def login(user_data: schemas.UserAuth, db: Session = Depends(get_db)):
    db_user = db.query(models.User).filter(models.User.username == user_data.username).first()
    if not db_user or not verify_password(user_data.password, db_user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid username or password")
    
    user_settings = db.query(models.UserSettings).filter(models.UserSettings.user_id == db_user.id).first()
    
    if not user_settings:
        current_settings = {"das": 10, "arr": 2, "block_skin": "default"}
    else:
        current_settings = {
            "das": user_settings.das,
            "arr": user_settings.arr,
            "block_skin": user_settings.block_skin
        }
    
    return {
        "status": "success",
        "access_token": f"mock-jwt-token-for-{db_user.username}",
        "id": db_user.id,
        "username": db_user.username,
        "elo_rating": db_user.elo_rating,
        "settings": current_settings
    }

@app.get("/api/leaderboard", response_model=List[schemas.LeaderboardUser], tags=["Stats"])
def get_leaderboard(db: Session = Depends(get_db)):
    return db.query(models.User).order_by(models.User.elo_rating.desc()).limit(10).all()

@app.get("/api/matches/{match_id}/replay", response_model=schemas.MatchReplayResponse, tags=["Stats"])
def get_match_replay(match_id: int, db: Session = Depends(get_db)):
    match = db.query(models.MatchHistory).filter(models.MatchHistory.id == match_id).first()
    if not match:
        raise HTTPException(status_code=404, detail="Match not found")
    return match

from sqlalchemy import or_

@app.get("/api/users/{user_id}/matches", response_model=List[schemas.MatchSummaryResponse], tags=["Stats"])
def get_user_matches(user_id: int, db: Session = Depends(get_db)):
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    matches = db.query(models.MatchHistory).filter(
        or_(
            models.MatchHistory.player1_id == user_id,
            models.MatchHistory.player2_id == user_id
        )
    ).order_by(models.MatchHistory.played_at.desc()).limit(20).all()

    return matches


@app.put("/api/user/settings", tags=["User"])
def update_user_settings(settings_data: schemas.UserSettingsUpdate, db: Session = Depends(get_db)):
    user = db.query(models.User).filter(models.User.id == settings_data.user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")

    db_settings = db.query(models.UserSettings).filter(models.UserSettings.user_id == settings_data.user_id).first()
    
    if db_settings:
        db_settings.das = settings_data.das
        db_settings.arr = settings_data.arr
        db_settings.block_skin = settings_data.block_skin
    else:
        db_settings = models.UserSettings(
            user_id=settings_data.user_id,
            das=settings_data.das,
            arr=settings_data.arr,
            block_skin=settings_data.block_skin
        )
        db.add(db_settings)
        
    db.commit()
    return {"status": "success", "message": "Settings updated successfully"}

# УПРАВЛЕНИЕ ЛОББИ

@app.post("/api/lobby/create", response_model=schemas.LobbyResponse, tags=["Lobby"])
def create_lobby(lobby_data: schemas.LobbyCreate, db: Session = Depends(get_db)):
    host = db.query(models.User).filter(models.User.id == lobby_data.host_id).first()
    if not host:
        raise HTTPException(status_code=44, detail="Host user not found")

    generated_room_id = str(uuid.uuid4())
    generated_code = str(random.randint(1000, 9999))

    new_room = models.GameRoom(
        room_id=generated_room_id,
        invite_code=generated_code,
        host_id=host.id,
        status="waiting"
    )
    db.add(new_room)
    db.commit()

    return {
        "status": "success",
        "room_id": generated_room_id,
        "invite_code": generated_code,
        "host_username": host.username
    }


@app.post("/api/lobby/join", tags=["Lobby"])
def join_lobby(invite_code: str, player_id: int, db: Session = Depends(get_db)):
    room = db.query(models.GameRoom).filter(
        models.GameRoom.invite_code == invite_code,
        models.GameRoom.status == "waiting"
    ).first()

    if not room:
        raise HTTPException(status_code=404, detail="Active room with this code not found")
    
    if room.host_id == player_id:
        raise HTTPException(status_code=400, detail="You cannot join your own room as an opponent")

    # Проверяем игрока
    player = db.query(models.User).filter(models.User.id == player_id).first()
    if not player:
        raise HTTPException(status_code=404, detail="Player not found")

    room.opponent_id = player.id
    room.status = "playing"
    db.commit()

    return {
        "status": "success",
        "message": "Successfully joined the room",
        "room_id": room.room_id
    }


# СВЯЗКА С ИГРОВЫМ ПРОЦЕССОМ

@app.websocket("/ws/match/{room_id}")
async def websocket_game_endpoint(websocket: WebSocket, room_id: str, db: Session = Depends(get_db)):
    db_room = db.query(models.GameRoom).filter(
        models.GameRoom.room_id == room_id,
        models.GameRoom.status == "playing"
    ).first()

    if not db_room:
        await websocket.accept()
        await websocket.close(code=4002, reason="Room not found or not ready")
        return

    success = await manager.connect(room_id, websocket)
    if not success:
        return

    try:
        await manager.send_personal_message(
            {"status": "connected", "message": "Connected to match session"}, 
            websocket
        )

        while True:
            data = await websocket.receive_json()
            action = data.get("action")

            if action == "player_state_update":
                manager.log_event(room_id, {"player_action": "move", "data": data}, sender_ws=websocket)
                await manager.send_to_opponent(data, room_id, sender_ws=websocket)

            elif action == "send_garbage":
                lines_cleared = data.get("lines_cleared", 0)
                await manager.handle_garbage_attack(
                    room_id=room_id, 
                    lines_cleared=lines_cleared, 
                    sender_ws=websocket
                )
                
            elif action == "match_start":
                manager.log_event(room_id, {"player_action": "match_start"}, sender_ws=websocket)
                await manager.broadcast_to_room({"action": "match_start", "status": "ready"}, room_id)

            elif action == "game_over":
                await manager.save_and_close_match(
                    room_id=room_id, 
                    loser_ws=websocket, 
                    db=db, 
                    reason="Top out (Grid filled)"
                )
                break

    except WebSocketDisconnect:
        await manager.save_and_close_match(
            room_id=room_id, 
            loser_ws=websocket, 
            db=db, 
            reason="Opponent disconnected"
        )
        manager.disconnect(room_id, websocket)

if __name__ == "__main__":
    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
