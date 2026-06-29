import json
import unittest

from directpass_harness import AuthContext, AuthStream, StaticTokenVerifier


class AuthStreamTest(unittest.TestCase):
    def setUp(self) -> None:
        verifier = StaticTokenVerifier(
            {
                "valid-token": AuthContext(
                    subject="user-123",
                    scopes=frozenset({"rpc:echo"}),
                    claims={"tenant": "directpass"},
                )
            }
        )
        self.stream = AuthStream(verifier, {"echo": self.echo})

    def echo(self, request, context):
        context.require_scope("rpc:echo")
        return {"subject": context.subject, "params": request.params}

    def test_authenticated_request_dispatches_to_handler(self) -> None:
        response = self.stream.handle_line(
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": "req-1",
                    "method": "echo",
                    "params": {"message": "hello"},
                    "auth": "Bearer valid-token",
                }
            )
        )

        self.assertEqual(response["id"], "req-1")
        self.assertEqual(
            response["result"],
            {"subject": "user-123", "params": {"message": "hello"}},
        )

    def test_invalid_token_returns_unauthorized_error(self) -> None:
        response = self.stream.handle_line(
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 7,
                    "method": "echo",
                    "auth": "Bearer missing-token",
                }
            )
        )

        self.assertEqual(response["id"], 7)
        self.assertEqual(response["error"]["code"], -32001)

    def test_stream_handles_multiple_newline_delimited_requests(self) -> None:
        responses = self.stream.handle_lines(
            [
                "",
                '{"jsonrpc":"2.0","id":1,"method":"echo","auth":"Bearer valid-token"}',
                '{"jsonrpc":"2.0","id":2,"method":"missing","auth":"Bearer valid-token"}',
            ]
        )

        self.assertEqual(len(responses), 2)
        self.assertIn('"result"', responses[0])
        self.assertIn('"code":-32601', responses[1])

    def test_handler_scope_failure_returns_forbidden_error(self) -> None:
        stream = AuthStream(
            StaticTokenVerifier(
                {
                    "limited": AuthContext(
                        subject="user-456",
                        scopes=frozenset(),
                        claims={},
                    )
                }
            ),
            {"echo": self.echo},
        )

        response = stream.handle_line(
            '{"jsonrpc":"2.0","id":"limited","method":"echo","auth":"Bearer limited"}'
        )

        self.assertEqual(response["error"]["code"], -32003)
        self.assertEqual(response["error"]["data"], {"required_scope": "rpc:echo"})

    def test_unexpected_handler_failure_is_sanitized(self) -> None:
        def broken_handler(_request, _context):
            raise RuntimeError("sensitive failure")

        stream = AuthStream(
            StaticTokenVerifier(
                {
                    "valid-token": AuthContext(
                        subject="user-123",
                        scopes=frozenset({"rpc:echo"}),
                        claims={},
                    )
                }
            ),
            {"broken": broken_handler},
        )

        response = stream.handle_line(
            '{"jsonrpc":"2.0","id":"boom","method":"broken","auth":"Bearer valid-token"}'
        )

        self.assertEqual(response["error"], {"code": -32603, "message": "Internal error"})


if __name__ == "__main__":
    unittest.main()
