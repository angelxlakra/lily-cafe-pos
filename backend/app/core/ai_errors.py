"""What to tell the owner when a call to the AI model fails."""

import openai


def ai_error_detail(error: Exception, otherwise: str) -> str:
    """Trying again can't fix a key that is expired, refused or out of credit, so say so; else `otherwise`."""
    if isinstance(error, (openai.AuthenticationError, openai.PermissionDeniedError)) or getattr(error, "code", None) == "insufficient_quota":
        return "The app's AI key has expired or run out of credit, so it can't read typed text. It needs renewing on the server."
    return otherwise
