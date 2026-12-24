package generator

import "google.golang.org/genai"

func int64Ptr(v int) *int64 {
	n := int64(v)
	return &n
}

// BuildGameSchema returns a fresh structured-output schema for nConnections x nEntries.
func BuildGameSchema(nConnections, nEntries int) *genai.Schema {
	connectionSchema := &genai.Schema{
		Type:        genai.TypeObject,
		Description: "A connection composed of a group of thematically connected entries.",
		Properties: map[string]*genai.Schema{
			"difficulty": {
				Type:        genai.TypeString,
				Description: "The difficulty of the connection in UPPER_CASE.",
				Enum:        []string{"STRAIGHTFORWARD", "CHALLENGING", "SUBTLE", "TRICKY"},
			},
			"description": {
				Type:        genai.TypeString,
				Description: "The concise category title revealed when the connection is solved.",
			},
			"explanation": {
				Type: genai.TypeString,
				Description: "A concise 1-2 sentence explanation of how the entries satisfy the category. " +
					"For straightforward semantic groups, summarize the link briefly; " +
					"for wordplay, fill-in-the-blank, or trivia, explicitly show how each entry fits the rule.",
			},
			"entries": {
				Type:        genai.TypeArray,
				Description: "The entries in the connection.",
				MinItems:    int64Ptr(nEntries),
				MaxItems:    int64Ptr(nEntries),
				Items: &genai.Schema{
					Type:        genai.TypeString,
					Description: "An entry in the connection in UPPER_CASE.",
				},
			},
		},
		Required:         []string{"difficulty", "description", "explanation", "entries"},
		PropertyOrdering: []string{"difficulty", "description", "explanation", "entries"},
	}

	return &genai.Schema{
		Type:        genai.TypeArray,
		Description: "A list of connections.",
		MinItems:    int64Ptr(nConnections),
		MaxItems:    int64Ptr(nConnections),
		Items:       connectionSchema,
	}
}
