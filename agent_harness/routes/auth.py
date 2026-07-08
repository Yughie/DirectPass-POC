"""Authentication and callback routes."""


def register(runtime) -> None:
    @runtime.app.get("/api/auth/start")
    def api_auth_start() -> runtime.RedirectResponse:
        settings = runtime.auth_settings()
        state = runtime.secrets.token_urlsafe(24)
        record = runtime.token_store.create_pkce_record(
            state=state,
            redirect_uri=settings["redirect_uri"],
            scopes=runtime.DEFAULT_SCOPES,
        )
        return runtime.RedirectResponse(runtime.build_authorization_url(state, record.code_challenge))

    @runtime.app.get("/api/auth/callback")
    def api_auth_callback(code: str, state: str) -> runtime.RedirectResponse:
        settings = runtime.auth_settings()
        try:
            code_verifier = runtime.token_store.consume_pkce_verifier(state)
        except runtime.PkceStorageError as exc:
            error_url = runtime.frontend_redirect_url(settings["frontend_url"], auth_error=str(exc))
            return runtime.RedirectResponse(error_url, status_code=303)

        try:
            payload = runtime.auth_code_exchanger(
                code=code,
                code_verifier=code_verifier,
                redirect_uri=settings["redirect_uri"],
            )
            identity_payload = runtime.token_identity_payload(payload)
            subject = runtime.subject_from_token_payload(identity_payload)
            account_id = runtime.account_id_from_token_payload(identity_payload, subject)
            runtime.token_store.save_token_record(
                subject=subject,
                account_id=account_id,
                access_token=str(payload["access_token"]),
                refresh_token=payload.get("refresh_token"),
                expires_in_seconds=int(payload.get("expires_in", 3600)),
                token_type=str(payload.get("token_type", "Bearer")),
                scopes=runtime.token_scopes(payload),
            )
            runtime.set_current_chat_identity(subject, account_id)
        except Exception as exc:
            error_url = runtime.frontend_redirect_url(settings["frontend_url"], auth_error=str(exc))
            return runtime.RedirectResponse(error_url, status_code=303)

        return runtime.RedirectResponse(
            runtime.frontend_redirect_url(settings["frontend_url"], connected="1"),
            status_code=303,
        )

    @runtime.auth_listener_app.get("/auth/callback")
    def auth_callback_listener(code: str, state: str) -> runtime.HTMLResponse:
        response = api_auth_callback(code=code, state=state)
        target_url = response.headers["location"]
        parsed = runtime.parse.urlparse(target_url)
        query = runtime.parse.parse_qs(parsed.query)
        error = query.get("auth_error", [None])[0]
        status_code = 200 if response.status_code < 400 and error is None else 400
        return runtime.HTMLResponse(
            runtime.auth_completion_html(runtime.auth_settings()["frontend_url"], error=error),
            status_code=status_code,
        )

    runtime.api_auth_start = api_auth_start
    runtime.api_auth_callback = api_auth_callback
    runtime.auth_callback_listener = auth_callback_listener
