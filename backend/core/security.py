import logging
import os
import time
from typing import List, Optional

import jwt
from fastapi import Depends, HTTPException, WebSocket, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

logger = logging.getLogger("wealthquant.security")

security = HTTPBearer()

from dotenv import load_dotenv

# Load configuration from environment
# FIX-003: Secret Management (No fallback secrets)
if not os.getenv("JWT_SECRET_KEY"):
    env_path = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env"
    )
    if os.path.exists(env_path):
        load_dotenv(env_path)

SECRET_KEY = os.getenv("JWT_SECRET_KEY")
if not SECRET_KEY:
    raise RuntimeError(
        "CRITICAL ERROR: JWT_SECRET_KEY environment variable is missing. Halting startup."
    )

ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 15
REFRESH_TOKEN_EXPIRE_DAYS = 7


def create_access_token(
    data: dict, expires_delta: int = ACCESS_TOKEN_EXPIRE_MINUTES * 60
):
    to_encode = data.copy()
    expire = time.time() + expires_delta
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)


def create_refresh_token(
    data: dict, expires_delta: int = REFRESH_TOKEN_EXPIRE_DAYS * 86400
):
    to_encode = data.copy()
    expire = time.time() + expires_delta
    to_encode.update({"exp": expire, "type": "refresh"})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)


def decode_token(token: str):
    try:
        return jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    except jwt.ExpiredSignatureError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Signature expired. Please re-authenticate.",
        )
    except jwt.PyJWTError as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Authentication failed: {str(e)}",
        )


optional_security = HTTPBearer(auto_error=False)


def verify_token(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(optional_security),
) -> dict:
    """
    HTTPBearer authentication token dependency validation.
    Returns decoded token payload.
    Raises HTTPException 401 if unauthenticated, unless ALLOW_ANONYMOUS_DEV_ADMIN=1.
    """
    is_dev = os.getenv("ALLOW_ANONYMOUS_DEV_ADMIN") == "1"

    if (
        not credentials
        or not credentials.credentials
        or credentials.credentials in ("undefined", "null", "")
    ):
        if is_dev:
            logger.warning(
                "SECURITY WARNING: ALLOW_ANONYMOUS_DEV_ADMIN=1 is active; "
                "bypassing authentication as local admin/trader."
            )
            return {"sub": "wealthquant_local", "roles": ["admin", "trader"]}
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials required",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token = credentials.credentials
    try:
        payload = decode_token(token)
    except HTTPException:
        if is_dev:
            logger.warning(
                "SECURITY WARNING: Invalid or expired token received with ALLOW_ANONYMOUS_DEV_ADMIN=1 active; "
                "recovering session as local admin/trader."
            )
            return {"sub": "wealthquant_local", "roles": ["admin", "trader"]}
        raise

    user_id = payload.get("sub")
    if not user_id:
        if is_dev:
            return {"sub": "wealthquant_local", "roles": ["admin", "trader"]}
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials: Subject claim not found",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return payload


def optional_verify_token(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(optional_security),
) -> Optional[dict]:
    if not credentials:
        return None
    try:
        return decode_token(credentials.credentials)
    except Exception:
        return None


async def verify_token_websocket(websocket: WebSocket) -> Optional[dict]:
    """
    WebSocket Authentication (FIX-001)
    Extracts token from query parameters and validates it.
    """
    is_dev = os.getenv("ALLOW_ANONYMOUS_DEV_ADMIN") == "1"
    token = websocket.query_params.get("token")
    if not token or token in ("undefined", "null", ""):
        if is_dev:
            return {"sub": "wealthquant_local", "roles": ["admin", "trader"]}
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return None
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        return payload
    except jwt.PyJWTError:
        if is_dev:
            return {"sub": "wealthquant_local", "roles": ["admin", "trader"]}
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return None


# FIX-002: Role-Based Access Control (RBAC)
class RoleChecker:
    def __init__(self, allowed_roles: List[str]):
        self.allowed_roles = allowed_roles

    def __call__(self, payload: dict = Depends(verify_token)):
        if not payload:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid credentials: Authentication failed",
            )
        user_roles = payload.get("roles", [])
        if not any(role in self.allowed_roles for role in user_roles):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Operation not permitted: Insufficient privileges",
            )
        return payload
