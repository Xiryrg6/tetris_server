from pydantic import BaseModel
from datetime import datetime
from typing import Optional, List, Dict, Any

# Что мы требуем от пользователя при регистрации или входе
class UserAuth(BaseModel):
    username: str
    password: str

# Для получения настроек
class UserSettingsUpdate(BaseModel):
    user_id: int
    das: int
    arr: int
    block_skin: str

# Для отдачи настроек
class UserSettingsSchema(BaseModel):
    das: int
    arr: int
    block_skin: str

# Что мы возвращаем пользователю при успешном логине
class TokenResponse(BaseModel):
    status: str
    access_token: str
    username: str
    elo_rating: int
    id: int
    settings: UserSettingsSchema

# Схема для отображения игрока в таблице лидеров
class LeaderboardUser(BaseModel):
    username: str
    elo_rating: int

    class Config:
        from_attributes = True

# Что нужно прислать для создания комнаты
class LobbyCreate(BaseModel):
    host_id: int

# Что сервер отдаст фронтенду в ответ
class LobbyResponse(BaseModel):
    status: str
    room_id: str
    invite_code: str
    host_username: str

# Для отдачи повтора матча
class MatchReplayResponse(BaseModel):
    id: int
    player1_id: int
    player2_id: int
    winner_id: Optional[int]
    game_log: Optional[List[Dict[str, Any]]]

    class Config:
        from_attributes = True

class MatchSummaryResponse(BaseModel):
    id: int
    player1_id: int
    player2_id: int
    winner_id: Optional[int]
    played_at: datetime

    class Config:
        from_attributes = True
