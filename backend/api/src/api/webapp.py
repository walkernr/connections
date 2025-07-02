from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from .routers import (
    generate_game,
    fetch_game,
    start_game,
    check_game_state,
    submit_connection,
)
from .settings import settings

app = FastAPI(
    title="Connections Game API",
    description="API for playing a Connections-style word game.",
    version="1.0.0",
)

# Configure CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.ALLOWED_HOSTS,  # Allows the frontend to connect
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Include routers
app.include_router(generate_game.router, prefix="/api", tags=["Game"])
app.include_router(fetch_game.router, prefix="/api", tags=["Game"])
app.include_router(start_game.router, prefix="/api", tags=["Game"])
app.include_router(check_game_state.router, prefix="/api", tags=["Game"])
app.include_router(submit_connection.router, prefix="/api", tags=["Game"])


@app.get("/", tags=["Root"])
async def read_root():
    return {"message": "Welcome to the Connections Game API!"}
