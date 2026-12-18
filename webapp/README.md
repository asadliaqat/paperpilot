# PaperPilot web app setup

## Local authentication setup

PaperPilot accounts use email and password. Configure MongoDB and the backend environment using `webapp/backend/.env.example`, then start the backend and frontend as described in the repository setup instructions.

## Deleting chats

Each chat in **Recent research** has a trash control. Deletion asks for confirmation and permanently removes the conversation, messages, paper revisions, research jobs, and generated files belonging to that chat. Chats with queued, running, or paused research cannot be deleted until that work finishes or is stopped. The backend checks ownership before deletion.
