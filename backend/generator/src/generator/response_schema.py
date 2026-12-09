from google.genai.types import Schema, Type

connection_schema = Schema(
    type=Type.OBJECT,
    description="A connection composed of a group of thematically connected entries.",
    properties={
        "difficulty": Schema(
            type=Type.STRING,
            description="The difficulty of the connection in UPPER_CASE.",
            enum=["STRAIGHTFORWARD", "CHALLENGING", "SUBTLE", "TRICKY"],
        ),
        "description": Schema(
            type=Type.STRING,
            description="The concise category title revealed when the connection is solved.",
        ),
        "explanation": Schema(
            type=Type.STRING,
            description=(
                "A concise 1-2 sentence explanation of how the entries satisfy the category. "
                "For straightforward semantic groups, summarize the link briefly; "
                "for wordplay, fill-in-the-blank, or trivia, explicitly show how each entry fits the rule."
            ),
        ),
        "entries": Schema(
            type=Type.ARRAY,
            description="The entries in the connection.",
            items=Schema(
                type=Type.STRING,
                description="An entry in the connection in UPPER_CASE.",
            ),
        ),
    },
    required=["difficulty", "description", "explanation", "entries"],
    property_ordering=["difficulty", "description", "explanation", "entries"],
)


game_schema = Schema(
    type=Type.ARRAY,
    description="A list of connections.",
    items=connection_schema,
)
