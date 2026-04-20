import os
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

_bearer = HTTPBearer()
_API_TOKEN = os.getenv("API_TOKEN", "")


def verify_token(creds: HTTPAuthorizationCredentials = Depends(_bearer)) -> None:
    if not _API_TOKEN:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="API_TOKEN not configured")
    if creds.credentials != _API_TOKEN:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token")
