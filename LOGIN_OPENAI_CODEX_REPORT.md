# DirectPass Login and OpenAI/Codex Integration Report

## 1. Simple Overview

This repository builds a small local application called DirectPass. Its main job is to let a user connect a ChatGPT/OpenAI account, store the login token locally, and then use that token to send chat requests to a Codex-style OpenAI backend.

In plain English, the flow is:

1. The user opens the React web page.
2. The user clicks `Connect ChatGPT Account`.
3. The backend redirects the user to OpenAI's login page.
4. OpenAI sends the user back with a temporary authorization code.
5. The backend exchanges that code for access tokens.
6. The tokens are saved locally in `.agents/state/auth_tokens.json`.
7. The chat UI can then send messages through the backend.
8. The backend calls the Codex Responses endpoint using the stored token.
9. The assistant response is streamed back to the browser.

The browser never talks directly to OpenAI. The browser talks to the local FastAPI backend, and the backend talks to OpenAI/Codex.

## 2. Main Technologies Used

### Python

Python is used for the backend application and most of the harness logic.

Important files:

- `agent_harness/app.py`
- `src/directpass_harness/pkce_storage.py`
- `src/directpass_harness/network_layer.py`
- `src/directpass_harness/response_connector.py`
- `src/directpass_harness/auth_stream.py`

Python handles login redirects, token storage, token refresh logic, API requests to OpenAI/Codex, streaming response parsing, and tests.

### FastAPI

FastAPI is the Python web framework used for the backend server.

It creates HTTP routes such as:

- `GET /api/auth/start`
- `GET /api/auth/callback`
- `POST /api/chat/stream`
- `GET /api/state`
- `WebSocket /api/stream`

FastAPI is used because it can serve normal HTTP endpoints, streaming HTTP responses, and WebSocket connections in one application.

### Uvicorn

Uvicorn runs the FastAPI app as a local development server.

The README shows this command:

```sh
python -m uvicorn agent_harness.app:app --reload --host 127.0.0.1 --port 8000
```

There is also a second small Uvicorn server started on port `1455` for the OpenAI login callback:

```text
http://localhost:1455/auth/callback
```

This callback listener exists because the OpenAI OAuth flow sends the browser back to a redirect URL after login.

### React

React is used for the frontend user interface.

Important file:

- `frontend/src/App.jsx`

The React app shows two main screens:

- A login screen with `Connect ChatGPT Account`.
- A chat screen where the user can send prompts and see streamed assistant output.

### Vite

Vite is the development server/build tool for the React frontend.

The frontend normally runs at:

```text
http://127.0.0.1:5173
```

The backend allows this frontend origin through CORS settings.

### CORS

CORS means Cross-Origin Resource Sharing.

The frontend runs on port `5173`, while the backend runs on port `8000`. Browsers normally block one website from calling another unless the backend says it is allowed.

In `agent_harness/app.py`, the backend allows:

- `http://127.0.0.1:5173`
- `http://localhost:5173`

This lets the React app safely call the backend during local development.

## 3. How Login Works

The repository uses OAuth with PKCE.

That sounds complicated, but the idea is simple:

- OAuth lets the user sign in with OpenAI/ChatGPT instead of creating a new password for this app.
- PKCE adds extra protection so that the temporary login code cannot easily be stolen and reused.

### Step 1: User Clicks Login

In `frontend/src/App.jsx`, the login button calls:

```js
window.location.assign(`${apiOrigin}/api/auth/start`);
```

That sends the browser to the backend route:

```text
GET /api/auth/start
```

### Step 2: Backend Creates a PKCE Record

In `agent_harness/app.py`, `api_auth_start()` creates:

- A random `state`
- A PKCE `code_verifier`
- A PKCE `code_challenge`

The PKCE record is stored by `FilePkceTokenStore` in:

```text
.agents/state/auth_tokens.json
```

The `state` helps the backend recognize that the callback belongs to a login request it created.

The `code_verifier` is a secret that stays on the local backend.

The `code_challenge` is a hashed version of the secret that gets sent to OpenAI.

### Step 3: Backend Redirects to OpenAI Login

The backend builds an authorization URL using:

```python
build_authorization_url(state, record.code_challenge)
```

The default authorization URL is:

```text
https://auth.openai.com/oauth/authorize
```

The URL includes important fields:

- `response_type=code`
- `client_id=app_EMoamEEZ73f0CkXaXp7hrann`
- `redirect_uri=http://localhost:1455/auth/callback`
- `scope=openid profile email offline_access`
- `code_challenge_method=S256`
- `code_challenge=...`
- `state=...`

The user is then redirected to OpenAI's login page.

### Step 4: OpenAI Redirects Back

After login, OpenAI redirects the browser back to:

```text
http://localhost:1455/auth/callback
```

That route is handled by `auth_listener_app` in `agent_harness/app.py`.

The callback receives:

- `code`
- `state`

The `code` is temporary. It is not the final access token.

### Step 5: Backend Exchanges the Code for Tokens

The backend calls:

```python
exchange_auth_code(...)
```

This sends a `POST` request to:

```text
https://auth.openai.com/oauth/token
```

It includes:

- The temporary authorization `code`
- The saved PKCE `code_verifier`
- The redirect URI
- The client ID

If everything matches, OpenAI returns token information such as:

- `access_token`
- `refresh_token`
- `expires_in`
- `token_type`
- `scope`

### Step 6: Backend Stores the Tokens

The backend saves the token using:

```python
token_store.save_token_record(...)
```

This is implemented in:

```text
src/directpass_harness/pkce_storage.py
```

The stored token record contains:

- The user or account subject
- Access token
- Refresh token
- Token type, usually `Bearer`
- Scopes
- Issue time
- Expiration time

This is how the app remembers that the user has connected their ChatGPT account.

## 4. How the Chat Request Uses the Login

Once the login has succeeded, the frontend switches to the chat screen.

When the user sends a message, `frontend/src/App.jsx` calls:

```text
POST /api/chat/stream
```

The backend receives the prompt and builds a Responses-style payload.

Important code:

- `compact_chat_payload()` in `agent_harness/app.py`
- `DirectPassNetworkClient` in `src/directpass_harness/network_layer.py`
- `CodexResponsesConnector` in `src/directpass_harness/response_connector.py`

The payload includes:

- `model`
- `instructions`
- `input`
- `tools`
- `tool_choice`
- `parallel_tool_calls`
- `stream`
- `store`

The repository currently uses this model string:

```text
gpt-5.5
```

The request is sent to:

```text
https://chatgpt.com/backend-api/codex/responses
```

The backend adds these headers:

- `authorization: Bearer <access_token>`
- `chatgpt-account-id: <account_id>`
- `accept: text/event-stream`
- `content-type: application/json`

This is where the stored login token becomes useful. Without the access token, the backend cannot make the Codex request.

## 5. WebSocket vs SSE

This repository uses two different streaming technologies.

They are easy to confuse, so here is the difference.

### WebSocket

WebSocket is a two-way live connection between browser and backend.

In this repository, WebSocket is used for dashboard or runner status events.

Frontend:

```js
new WebSocket(`${streamOrigin}/api/stream`)
```

Backend:

```text
WebSocket /api/stream
```

The backend accepts the WebSocket and sends JSON messages such as:

```json
{
  "event": "connected",
  "active_task_id": null
}
```

So WebSocket is used for live application status.

It is not the main mechanism for sending the assistant's OpenAI/Codex answer.

### SSE

SSE means Server-Sent Events.

SSE is a one-way stream from server to client over normal HTTP.

In this repository, SSE is used for the assistant response stream.

The frontend sends:

```text
POST /api/chat/stream
```

The backend returns:

```text
content-type: text/event-stream
```

The OpenAI/Codex backend also streams events as SSE. The local backend receives those events, parses them, and forwards them to the React app.

The frontend looks for events like:

```text
response.output_text.delta
```

Those delta events contain small pieces of the assistant's answer. The UI appends each piece to the current assistant message.

## 6. Token Refresh

Access tokens expire. That is normal.

The project supports refresh behavior in two places:

- `DirectPassNetworkClient` in `src/directpass_harness/network_layer.py`
- `RefreshingTokenVerifier` in `src/directpass_harness/auth_stream.py`

The idea is:

1. Try to load the current token.
2. If the token is still valid, use it.
3. If it is expired, look for a refresh token.
4. Use the refresh token to get a new access token.
5. Save the new token.
6. Continue the request.

If there is no valid token and no refresh token, the request fails with an authentication error.

## 7. Local Tools and Codex-Style Tool Use

The chat payload includes one local tool definition:

```text
read_file
```

This is defined in `agent_harness/app.py` as `LOCAL_TOOL_DEFINITIONS`.

The implementation is in:

```text
src/directpass_harness/mcp_tools.py
```

The `read_file` tool is allowed to read files from the current DirectPass workspace. The code checks that the requested path stays inside the workspace so a tool call cannot escape into unrelated directories.

This is similar to how agent systems let a model request tool calls, but the repository keeps the allowed tool list small and controlled.

## 8. JSON-RPC Auth Stream

The file `src/directpass_harness/auth_stream.py` implements an authenticated JSON-RPC request stream.

JSON-RPC is a simple message format for saying:

```json
{
  "jsonrpc": "2.0",
  "id": 1,
  "method": "echo",
  "auth": "Bearer token"
}
```

This part verifies bearer tokens before dispatching a method to a handler.

In beginner terms:

- The request says what method it wants to call.
- The request includes a bearer token.
- The backend verifies the token.
- If the token is valid, the backend runs the handler.
- If the token is missing or invalid, it returns `Unauthorized`.

This is separate from the React login screen, but it uses the same general idea of bearer-token authentication.

## 9. Security Ideas Used

### PKCE

PKCE protects the OAuth login flow. It makes the authorization code exchange safer by requiring a secret verifier that only the local app knows.

### State Parameter

The `state` value protects the login callback. It helps prove that the callback belongs to a login request started by this app.

### Bearer Tokens

The OpenAI/Codex request uses:

```text
authorization: Bearer <access_token>
```

Bearer means whoever has the token can use it, so the token must be protected.

### Local Token Store

Tokens are stored locally in:

```text
.agents/state/auth_tokens.json
```

The store writes files atomically and tries to set restrictive file permissions with `0o600`.

### Workspace Path Protection

The `read_file` tool checks that requested files stay inside the workspace root. This prevents a model/tool call from reading arbitrary files elsewhere on the machine.

## 10. Tests That Prove the Flow

The repository includes tests for the login and streaming flow.

Important test files:

- `tests/test_state_api.py`
- `tests/test_pkce_storage.py`
- `tests/test_network_layer.py`
- `tests/test_response_connector.py`
- `tests/test_token_refresh.py`
- `tests/test_frontend_dashboard.py`
- `tests/test_auth_stream.py`

Examples of what the tests check:

- `/api/auth/start` redirects to the OpenAI authorization URL.
- PKCE records are created and consumed only once.
- `/api/auth/callback` exchanges a code and stores tokens.
- Expired tokens can be refreshed.
- Codex requests include the bearer token and ChatGPT account ID.
- The frontend has a login button and WebSocket connection.
- The chat endpoint returns `text/event-stream`.

## 11. End-to-End Flow Diagram

```text
User
  |
  v
React frontend
  |
  | Click "Connect ChatGPT Account"
  v
FastAPI /api/auth/start
  |
  | Create PKCE verifier/challenge and state
  v
Redirect to OpenAI authorization page
  |
  | User logs in
  v
OpenAI redirects to localhost:1455/auth/callback
  |
  | Callback includes code and state
  v
FastAPI callback listener
  |
  | Exchange code + PKCE verifier for tokens
  v
Local token store
  |
  | Later, user sends chat message
  v
FastAPI /api/chat/stream
  |
  | Load stored access token
  v
Codex Responses connector
  |
  | POST to chatgpt.com backend with bearer token
  v
OpenAI/Codex SSE response stream
  |
  | Forward streamed events
  v
React chat UI
```

## 12. Beginner Summary

This repository does not create its own username/password login system. Instead, it uses OpenAI's OAuth login.

The most important pieces are:

- React shows the login and chat interface.
- FastAPI runs the local backend.
- OAuth lets the user connect their OpenAI/ChatGPT account.
- PKCE makes that login flow safer.
- Tokens are stored locally after login.
- The backend uses the stored access token to call the Codex Responses endpoint.
- SSE streams assistant text back to the browser.
- WebSocket streams live backend/dashboard status events.
- Tests verify the login, token storage, refresh, streaming, and frontend behavior.

The simplest way to think about the system is:

```text
React is the screen.
FastAPI is the local server.
OAuth/PKCE is the login method.
The token store remembers the login.
The Codex connector talks to OpenAI.
SSE streams the assistant's answer.
WebSocket streams live status updates.
```
