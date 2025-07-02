from copy import deepcopy
from google.genai.client import BaseApiClient, AsyncClient
from google.genai.types import (
    GenerateContentConfig,
    AutomaticFunctionCallingConfig,
    Content,
    Part,
)
from schemas.schemas import GameSpec, Connection
from .response_schema import game
from .system_instruction import generate_system_instruction


class GameGenerator:
    def __init__(self, api_key: str, model_version: str, generation_temperature: float):
        self.client = AsyncClient(
            api_client=BaseApiClient(
                api_key=api_key,
            )
        )
        self.model_version = model_version
        self.generation_temperature = generation_temperature

    async def create_game(self, n_connections: int, n_entries: int) -> GameSpec:
        game_spec = deepcopy(game)
        game_spec.min_items = n_connections
        game_spec.max_items = n_connections
        game_spec.items.properties["entries"].min_items = n_entries
        game_spec.items.properties["entries"].max_items = n_entries
        generation_config = GenerateContentConfig(
            system_instruction=generate_system_instruction(),
            temperature=self.generation_temperature,
            response_mime_type="application/json",
            response_schema=game_spec,
            automatic_function_calling=AutomaticFunctionCallingConfig(disable=True),
        )
        response = await self.client.models.generate_content(
            model=self.model_version,
            contents=[
                Content(
                    parts=[
                        Part.from_text(
                            text=f"Please construct a game of connections based on the provided instructions and schema.\nn_entries: {n_entries}\nn_connections: {n_connections}"
                        )
                    ]
                )
            ],
            config=generation_config,
        )
        return GameSpec(connections=[Connection(**conn) for conn in response.parsed])
