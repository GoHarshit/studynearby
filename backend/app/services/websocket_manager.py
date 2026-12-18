from collections import defaultdict
from fastapi import WebSocket


class ConnectionManager:
    def __init__(self):
        # Conversation ID -> connected WebSockets
        self.conversations = defaultdict(set)

        # User ID -> connected WebSockets
        self.users = defaultdict(set)

    # =====================================
    # CONNECT USER
    # =====================================

    async def connect(
        self, conversation_id: str, websocket: WebSocket, user_id: str | None = None
    ):
        await websocket.accept()

        self.conversations[str(conversation_id)].add(websocket)

        if user_id:
            self.users[str(user_id)].add(websocket)

    # =====================================
    # DISCONNECT USER
    # =====================================

    def disconnect(self, conversation_id, websocket, user_id=None):
        conversation_id = str(conversation_id)

        self.conversations[conversation_id].discard(websocket)

        if not self.conversations[conversation_id]:
            self.conversations.pop(conversation_id, None)

        # Remove connection from user registry
        if user_id:
            user_ids = [str(user_id)]
        else:
            user_ids = list(self.users.keys())

        for uid in user_ids:
            self.users[uid].discard(websocket)

            if not self.users[uid]:
                self.users.pop(uid, None)

    # =====================================
    # BROADCAST CHAT MESSAGE
    # =====================================

    async def broadcast(self, conversation_id: str, message: dict):
        connections = list(self.conversations.get(str(conversation_id), set()))

        for connection in connections:
            try:
                await connection.send_json(message)

            except Exception:
                self.disconnect(conversation_id, connection)

    # =====================================
    # SEND NOTIFICATION TO USER
    # =====================================

    async def send_to_user(self, user_id: str, notification: dict):
        connections = list(self.users.get(str(user_id), set()))

        for connection in connections:
            try:
                await connection.send_json(
                    {"type": "notification", "data": notification}
                )

            except Exception:
                self.users[str(user_id)].discard(connection)

    # =====================================
    # GLOBAL CONNECTION MANAGER
    # =====================================


manager = ConnectionManager()
