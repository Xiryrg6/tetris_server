# Спецификация JSON-запросов и ответов (Tetris Versus API)

Базовый URL: `http://127.0.0.1:8000`  
WebSocket URL: `ws://127.0.0.1:8000`

---

## 1. REST API

### 1.1. Регистрация пользователя
* **Метод и путь:** `POST /api/register`
* **Тело запроса (JSON):**
  ```json
  {
    "username": "alice",
    "password": "secret_password"
  }
  ```
* **Успешный ответ (`201 Created`):**
  ```json
  {
    "status": "success",
    "message": "User registered successfully"
  }
  ```
* **Ошибки:** `400 Bad Request` — имя пользователя уже занято.

---

### 1.2. Авторизация и загрузка профиля
* **Метод и путь:** `POST /api/auth`
* **Тело запроса (JSON):**
  ```json
  {
    "username": "alice",
    "password": "secret_password"
  }
  ```
* **Успешный ответ (`200 OK`):**
  ```json
  {
    "id": 1,
    "username": "alice",
    "elo_rating": 1000,
    "access_token": "mock-jwt-token-for-alice",
    "token_type": "bearer",
    "settings": {
      "das": 10,
      "arr": 2,
      "block_skin": "default"
    }
  }
  ```
* **Ошибки:** `401 Unauthorized` — неверный логин или пароль.

---

### 1.3. Обновление настроек управления (DAS / ARR / скин)
* **Метод и путь:** `PUT /api/user/settings`
* **Тело запроса (JSON):**
  ```json
  {
    "user_id": 1,
    "das": 8,
    "arr": 1,
    "block_skin": "neon"
  }
  ```
* **Успешный ответ (`200 OK`):**
  ```json
  {
    "status": "success",
    "message": "Settings updated"
  }
  ```
* **Ошибки:** `404 Not Found` — пользователь с указанным `user_id` не найден.

---

### 1.4. Создание игровой комнаты (лобби)
* **Метод и путь:** `POST /api/lobby/create`
* **Тело запроса (JSON):**
  ```json
  {
    "host_id": 1
  }
  ```
* **Успешный ответ (`200 OK`):**
  ```json
  {
    "room_id": "b92c1cb9-f2e7-44fc-87f0-10d0c81246f8",
    "invite_code": "4829",
    "status": "waiting"
  }
  ```
* **Ошибки:** `404 Not Found` — пользователь-хост не найден.

---

### 1.5. Подключение к игровой комнате по инвайт-коду
* **Метод и путь:** `POST /api/lobby/join`
* **Query-параметры:** `?invite_code=4829&player_id=2` (тело запроса пустое)
* **Успешный ответ (`200 OK`):**
  ```json
  {
    "status": "success",
    "room_id": "b92c1cb9-f2e7-44fc-87f0-10d0c81246f8",
    "message": "Connected to room"
  }
  ```
* **Ошибки:**
  * `400 Bad Request` — попытка зайти в собственную комнату (`host_id == player_id`).
  * `404 Not Found` — комната с таким кодом не найдена или уже заполнена.

---

### 1.6. Глобальная таблица лидеров (Топ-10)
* **Метод и путь:** `GET /api/leaderboard`
* **Успешный ответ (`200 OK`):**
  ```json
  [
    {
      "id": 2,
      "username": "bob",
      "elo_rating": 1025
    },
    {
      "id": 1,
      "username": "alice",
      "elo_rating": 975
    }
  ]
  ```

---

### 1.7. История матчей конкретного игрока (последние 20)
* **Метод и путь:** `GET /api/users/{user_id}/matches`
* **Успешный ответ (`200 OK`):**
  ```json
  [
    {
      "id": 1,
      "player1_id": 1,
      "player2_id": 2,
      "winner_id": 2,
      "played_at": "2026-12-15T09:15:30.123456"
    }
  ]
  ```
* **Ошибки:** `404 Not Found` — пользователь не найден.

---

### 1.8. Получение полного реплея матча
* **Метод и путь:** `GET /api/matches/{match_id}/replay`
* **Успешный ответ (`200 OK`):**
  ```json
  {
    "id": 1,
    "player1_id": 1,
    "player2_id": 2,
    "winner_id": 2,
    "game_log": [
      {
        "player_action": "match_start",
        "timestamp": "2026-12-15T09:15:28.100000",
        "sender": "host"
      },
      {
        "player_action": "move",
        "data": {
          "action": "player_state_update",
          "piece": "T",
          "x": 4,
          "y": 15
        },
        "timestamp": "2026-12-15T09:15:28.450000",
        "sender": "host"
      },
      {
        "player_action": "garbage_attack",
        "data": {
          "action": "receive_garbage",
          "count": 4,
          "hole_column": 5
        },
        "timestamp": "2026-12-15T09:15:28.900000",
        "sender": "opponent"
      },
      {
        "player_action": "match_finished",
        "winner_id": 2,
        "reason": "Top out (Grid filled)",
        "timestamp": "2026-12-15T09:15:29.400000",
        "sender": "system"
      }
    ]
  }
  ```
* **Ошибки:** `404 Not Found` — матч с указанным `match_id` не найден.

---

## 2. WebSocket API (`/ws/match/{room_id}`)

### 2.1. Подключение к сессии
* **Сервер → Клиенту (при успешном входе):**
  ```json
  {
    "system": "Connected to match room",
    "room_id": "b92c1cb9-f2e7-44fc-87f0-10d0c81246f8"
  }
  ```
* *Если комната не найдена или её статус не `"playing"`, сервер закрывает соединение с кодом `1008`.*

---

### 2.2. Синхронизация старта матча
* **Клиент → Серверу:**
  ```json
  {
    "action": "match_start"
  }
  ```
* **Сервер → Обоим клиентам (Broadcast):**
  ```json
  {
    "action": "match_start",
    "status": "ready"
  }
  ```

---

### 2.3. Трансляция состояния игрового поля
* **Клиент → Серверу:**
  ```json
  {
    "action": "player_state_update",
    "piece": "T",
    "x": 4,
    "y": 15,
    "grid": [[0, 0, 1], [1, 1, 1]]
  }
  ```
  *(Сервер не ограничивает состав полей внутри пакета и прозрачно ретранслирует JSON сопернику.)*
* **Сервер → Оппоненту:** отправляет полученный JSON без изменений.

---

### 2.4. Боевая система «мусорных» линий
* **Клиент → Серверу (при сжигании 2, 3 или 4 линий):**
  ```json
  {
    "action": "send_garbage",
    "lines_cleared": 4
  }
  ```
* **Сервер → Оппоненту (при `lines_cleared >= 2`):**
  ```json
  {
    "action": "receive_garbage",
    "count": 4,
    "hole_column": 5
  }
  ```
  *(Правила конвертации `lines_cleared` → `count`: `2 → 1`, `3 → 2`, `4 → 4`. `hole_column` — случайное число от `0` до `9`.)*

---

### 2.5. Завершение матча и пересчёт ELO
* **Клиент → Серверу (при переполнении стакана):**
  ```json
  {
    "action": "game_over"
  }
  ```
* **Сервер → Обоим клиентам (Broadcast при `game_over` или при `WebSocketDisconnect`):**
  ```json
  {
    "action": "match_finished",
    "winner_id": 2,
    "reason": "Top out (Grid filled)"
  }
  ```
  *(При разрыве соединения одним из игроков в поле `reason` передаётся `"Opponent disconnected"`, а соединение закрывается с кодом `1000`.)*
