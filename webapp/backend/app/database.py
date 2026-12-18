"""MongoDB client lifecycle and readiness helpers."""

from pymongo import ASCENDING, DESCENDING, MongoClient
from pymongo.errors import PyMongoError

from app.settings import settings

client: MongoClient | None = None
last_connection_error: str | None = None


def connect_to_mongodb() -> bool:
    """Connect and ping Atlas; return False if no URI is configured."""
    global client, last_connection_error
    if not settings.mongodb_uri:
        last_connection_error = "not_configured"
        return False

    candidate = MongoClient(
        settings.mongodb_uri,
        serverSelectionTimeoutMS=5000,
        connectTimeoutMS=5000,
        appname="PaperPilot",
    )
    try:
        candidate.admin.command("ping")
    except PyMongoError as exc:
        candidate.close()
        last_connection_error = type(exc).__name__
        raise

    if client is not None:
        client.close()
    client = candidate
    last_connection_error = None
    return True


def ensure_indexes() -> None:
    """Create the indexes required by authentication and per-user jobs."""
    database = get_database()
    if database is None:
        return
    database.users.create_index([("email_normalized", ASCENDING)], unique=True)
    database.sessions.create_index([("token_hash", ASCENDING)], unique=True)
    database.sessions.create_index([("expires_at", ASCENDING)], expireAfterSeconds=0)
    database.conversations.create_index([("user_id", ASCENDING), ("updated_at", DESCENDING)])
    database.conversation_messages.create_index([("conversation_id", ASCENDING), ("created_at", ASCENDING)])
    database.conversation_messages.create_index([("conversation_id", ASCENDING), ("client_message_id", ASCENDING)], unique=True, partialFilterExpression={"client_message_id": {"$type": "string"}})
    database.paper_revisions.create_index([("conversation_id", ASCENDING), ("revision_number", ASCENDING)], unique=True)
    database.research_jobs.create_index([("user_id", ASCENDING), ("created_at", DESCENDING)])
    database.research_jobs.create_index([("status", ASCENDING), ("created_at", ASCENDING)])
    database.research_jobs.create_index(
        [("user_id", ASCENDING), ("idempotency_key", ASCENDING)],
        unique=True,
        partialFilterExpression={"idempotency_key": {"$type": "string"}},
    )


def close_mongodb() -> None:
    global client
    if client is not None:
        client.close()
        client = None


def get_database():
    return client[settings.mongodb_database] if client is not None else None


def database_status() -> tuple[bool, str | None]:
    """Try a fresh connection when needed, returning safe status details."""
    global last_connection_error
    if client is None:
        try:
            if not connect_to_mongodb():
                return False, "MongoDB is not configured. Add MONGODB_URI to webapp/backend/.env."
            ensure_indexes()
        except PyMongoError as exc:
            return False, f"MongoDB is unavailable ({type(exc).__name__})."
    try:
        get_database().command("ping")
    except PyMongoError as exc:
        last_connection_error = type(exc).__name__
        return False, f"MongoDB is unavailable ({type(exc).__name__})."
    return True, None
