# Codex Responses Payload

The harness sends Codex requests to the Responses endpoint with a Responses-compatible body.

```json
{
  "model": "gpt-5.5",
  "instructions": "Clear assistant instructions, including local tool awareness.",
  "input": [
    {
      "type": "message",
      "id": "msg_unique",
      "role": "user",
      "content": [
        {
          "type": "input_text",
          "text": "User prompt"
        }
      ]
    }
  ],
  "tools": [
    {
      "type": "function",
      "name": "read_file",
      "description": "Read a UTF-8 text file from the current DirectPass workspace.",
      "parameters": {
        "type": "object",
        "properties": {
          "path": {
            "type": "string"
          }
        },
        "required": ["path"],
        "additionalProperties": false
      }
    }
  ],
  "tool_choice": "auto",
  "parallel_tool_calls": true,
  "store": false,
  "stream": true
}
```

Follow-up turns include the new user input plus `previous_response_id` from the last `response.completed` event. The UI appends only `response.output_text.delta` text and stores completed response ids without appending completed output text again.
