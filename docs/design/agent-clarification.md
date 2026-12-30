# Agent clarification inbox

The project provides an asynchronous question inbox shared by the agent and the
Godot editor. The agent asks before making a decision that requires operator
input, returns control to its host, and reads the answer before dependent work.
The inbox does not call an LLM or schedule an agent turn. The agent host decides
when to resume or check for an answer.

## MCP workflow

Call `ask_question` with the current scene revision, a question, optional context,
and up to eight suggested answers. Free text is always accepted. Supply your own
UUID as `question_id` to make a retried ask idempotent.

```json
{
  "name": "ask_question",
  "arguments": {
    "expected_revision": 0,
    "question_id": "e7ff7130-d062-47c2-84ed-66eb0b09ee3e",
    "question": "Which team spawn should remain clear?",
    "context": "The proposed decoration overlaps both spawn approaches.",
    "options": ["Team 1", "Team 2", "Both teams"]
  }
}
```

The tool returns immediately with `status: "pending"`. Read the question later
with `read_questions` and the same `question_id`. Do not perform dependent edits
while its status is pending. A cancelled question means the dependent decision
has no answer. A timeout or absent answer is never consent.

```json
{
  "name": "read_questions",
  "arguments": {"question_id": "e7ff7130-d062-47c2-84ed-66eb0b09ee3e"}
}
```

An operator or local client can submit an answer through `answer_question`.

```json
{
  "name": "answer_question",
  "arguments": {
    "question_id": "e7ff7130-d062-47c2-84ed-66eb0b09ee3e",
    "answer": "Keep both clear, including a ten-meter approach."
  }
}
```

`cancel_question` takes `question_id`. Repeating the same answer or cancellation
succeeds without another transition. Changing an answered or cancelled question
returns `question_closed`. Reusing an ask UUID for different content returns
`question_conflict`.

Every result reports `basis_revision`, `current_revision`, and `stale`. Answers
remain possible after a scene change. If `stale` is true, inspect the current
scene and regenerate the plan before dependent edits. An answer supplies
requirements; it never approves or commits edits. Preview and approval remain
separate operations.

## Editor workflow

In **Agent clarifications**, click **Refresh questions**, select a question, read
its context and suggestions, and enter an answer. Click **Submit answer** or
**Cancel question**. **Next page** shows older questions; refreshing returns to
the newest page. The panel refreshes only on request and after submitting a
response. Keep the agent and editor pointed at the same project directory.

The adjacent **Rule-based plan helper** parses a limited set of object moves.
It is not an LLM conversation. It requires explicit offsets and does not infer
what an ambiguous request means.

## Persistence and concurrency

Questions live in `questions.json` in the local project, outside canonical scene
state, journal, undo, and export. Do not store secrets or credentials in questions.
Writes use an independent short-lived `.questions-writer` lock and atomic file
replacement. The MCP scene owner can stay connected while the editor responds.

The backend opens `Mcp --headless PROJECT --questions-only` for inbox commands.
This mode bypasses the scene ownership lease and rejects every scene tool.
Question tools need no `session_id`; they have the same local filesystem trust
boundary as the project. HTTP question requests also use this mode. No network
callback, remote notification, or authentication system is introduced.

Questions have one terminal transition, from `pending` to `answered` or
`cancelled`. The inbox retains at most 256 questions. When full, a new ask evicts
the oldest terminal question. If all 256 questions are pending, it returns
`question_inbox_full`; answer or cancel a question before retrying. Reads return
at most 200 records, newest first, with `limit`, `offset`, `has_more`, and
`next_offset`. Optional `status` and `question_id` filters apply before paging.
Question text is limited to 2,000 characters; context and answers to 4,000;
each suggestion to 200. Empty text and duplicate suggestions are rejected.
