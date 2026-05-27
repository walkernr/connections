from google.genai.types import Schema, Type

connection_schema = Schema(
    type=Type.OBJECT,
    description="A connection composed of a group of thematically connected entries.",
    properties={
        "difficulty": Schema(
            type=Type.STRING,
            description="The difficulty of the connection in UPPER_CASE.",
            enum=["straightforward", "challenging", "subtle", "tricky"],
        ),
        "description": Schema(type=Type.STRING),
        "entries": Schema(
            type=Type.ARRAY,
            description="The entries in the connection.",
            items=Schema(
                type=Type.STRING,
                description="An entry in the connection in UPPER_CASE.",
            ),
        ),
    },
)


game_schema = Schema(
    type=Type.ARRAY,
    description="A list of connections.",
    items=connection_schema,
)
