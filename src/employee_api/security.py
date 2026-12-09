"""Protection of write operations with a secret API token.

The token is read from the ``API_TOKEN`` environment variable (or a local
``.env`` file that is not committed to Git). When it is not configured -
local development - write operations are open; in production it is required.
"""

from __future__ import annotations

import secrets
from typing import Annotated

from fastapi import Depends, Header, HTTPException, status

from employee_api.dependencies import SettingsDep

TOKEN_HEADER = "X-API-Token"


def require_token(
    settings: SettingsDep,
    token: Annotated[str | None, Header(alias=TOKEN_HEADER)] = None,
) -> None:
    """401 when a token is configured and the request has a wrong one."""
    if settings.api_token is None:
        return
    expected = settings.api_token.get_secret_value()
    if token is None or not secrets.compare_digest(token, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Missing or invalid {TOKEN_HEADER} header",
            headers={"WWW-Authenticate": TOKEN_HEADER},
        )


WriteAccess = Depends(require_token)
