# F23_TASK_ANSWER_CAPTURE Notes

- Fixed durable task final answer capture when the provider completes without `response.output_text.delta` events.
- Added regression coverage for `response.completed` payloads containing assistant `output_text`.
- Kept delta-based streaming answer capture as the preferred path when deltas are present.
