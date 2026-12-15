# app/websocket_mgr.py
from fastapi import WebSocket
from typing import Dict, List
from sqlalchemy.orm import Session
import app.models as models
import random
import datetime

class ConnectionManager:
    def __init__(self):
        self.active_rooms: Dict[str, List[WebSocket]] = {}
        self.match_logs: Dict[str, List[dict]] = {}

    async def connect(self, room_id: str, websocket: WebSocket):
        await websocket.accept()
        if room_id not in self.active_rooms:
            self.active_rooms[room_id] = []
            self.match_logs[room_id] = []
        
        if len(self.active_rooms[room_id]) < 2:
            self.active_rooms[room_id].append(websocket)
            return True
        else:
            await websocket.close(code=4001, reason="Room is full")
            return False

    def disconnect(self, room_id: str, websocket: WebSocket):
        if room_id in self.active_rooms:
            if websocket in self.active_rooms[room_id]:
                self.active_rooms[room_id].remove(websocket)
            if not self.active_rooms[room_id]:
                del self.active_rooms[room_id]

    def log_event(self, room_id: str, event_data: dict, sender_ws: WebSocket = None):
        if room_id in self.match_logs:
            event_data["timestamp"] = datetime.datetime.utcnow().isoformat()
            event_data["sender"] = "system"

            if sender_ws is not None and room_id in self.active_rooms:
                sockets = self.active_rooms[room_id]
                if len(sockets) > 0 and sender_ws is sockets[0]:
                    event_data["sender"] = "host"
                elif len(sockets) > 1 and sender_ws is sockets[1]:
                    event_data["sender"] = "opponent"

            self.match_logs[room_id].append(event_data)

    async def send_personal_message(self, message: dict, websocket: WebSocket):
        await websocket.send_json(message)

    async def broadcast_to_room(self, message: dict, room_id: str):
        if room_id in self.active_rooms:
            for connection in list(self.active_rooms[room_id]):
                try:
                    await connection.send_json(message)
                except Exception:
                    pass

    async def send_to_opponent(self, message: dict, room_id: str, sender_ws: WebSocket):
        if room_id in self.active_rooms:
            for connection in self.active_rooms[room_id]:
                if connection != sender_ws:
                    await connection.send_json(message)

    async def save_and_close_match(self, room_id: str, loser_ws: WebSocket, db: Session, reason: str):
        db_room = db.query(models.GameRoom).filter(
            models.GameRoom.room_id == room_id,
            models.GameRoom.status == "playing"
        ).first()

        if not db_room:
            return

        host_id = db_room.host_id
        opponent_id = db_room.opponent_id

        if len(self.active_rooms.get(room_id, [])) == 2:
            if loser_ws == self.active_rooms[room_id][0]:
                winner_id = opponent_id
                loser_id = host_id
            else:
                winner_id = host_id
                loser_id = opponent_id
        else:
            winner_id = opponent_id if loser_ws is None else host_id
            loser_id = host_id if winner_id == opponent_id else opponent_id

        # 1. Изменяем ELO-рейтинг в таблице пользователей
        winner = db.query(models.User).filter(models.User.id == winner_id).first()
        loser = db.query(models.User).filter(models.User.id == loser_id).first()

        if winner and loser:
            winner.elo_rating += 25
            loser.elo_rating = max(100, loser.elo_rating - 25) # Рейтинг не падает ниже 100

        # 2. Меняем статус комнаты
        db_room.status = "finished"

        # 3. Фиксируем финал партии в логе перед сохранением
        self.log_event(room_id, {
            "player_action": "match_finished",
            "winner_id": winner_id,
            "reason": reason
        })

        # 4. Извлекаем накопленный лог матча из оперативной памяти
        collected_log = self.match_logs.get(room_id, [])

        # 5. Записываем матч в историю MatchHistory
        new_history = models.MatchHistory(
            player1_id=host_id,
            player2_id=opponent_id,
            winner_id=winner_id,
            game_log=collected_log
        )
        db.add(new_history)
        db.commit()

        # 6. Оповещаем клиентов и очищаем оперативную память
        await self.broadcast_to_room({
            "action": "match_finished",
            "reason": reason,
            "winner_id": winner_id,
            "new_elo": winner.elo_rating if winner else 1000
        }, room_id)

        if room_id in self.match_logs:
            del self.match_logs[room_id]

        if room_id in self.active_rooms:
            for ws in list(self.active_rooms[room_id]):
                try:
                    await ws.close(code=1000, reason="Match ended")
                except:
                    pass
            del self.active_rooms[room_id]
    
    async def handle_garbage_attack(self, room_id: str, lines_cleared: int, sender_ws: WebSocket):
        garbage_count = 0
        if lines_cleared == 2:
            garbage_count = 1
        elif lines_cleared == 3:
            garbage_count = 2
        elif lines_cleared == 4:
            garbage_count = 4

        if garbage_count > 0:
            hole_column = random.randint(0, 9)

            attack_packet = {
                "action": "receive_garbage",
                "count": garbage_count,
                "hole_column": hole_column
            }

            self.log_event(
                room_id, 
                {"player_action": "garbage_attack", "data": attack_packet}, 
                sender_ws=sender_ws
            )

            await self.send_to_opponent(attack_packet, room_id, sender_ws=sender_ws)

manager = ConnectionManager()
