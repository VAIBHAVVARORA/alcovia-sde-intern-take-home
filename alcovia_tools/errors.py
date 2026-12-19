"""The one exception type tools raise, and the HTTP status each code maps to."""

FORBIDDEN = "forbidden"
NOT_FOUND = "not_found"
INVALID = "invalid_request"
CLARIFY = "needs_clarification"

HTTP_STATUS = {FORBIDDEN: 403, NOT_FOUND: 404, INVALID: 400, CLARIFY: 422}


class ToolError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message
