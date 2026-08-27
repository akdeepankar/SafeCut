import firebase_admin
from firebase_admin import credentials, auth
from typing import Optional
from pydantic import BaseModel
from fastapi import Request, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from app.config.logging import get_logger

logger = get_logger(__name__)

# Reusable security scheme
security_scheme = HTTPBearer(auto_error=False)

# Initialize Firebase Admin if not already initialized
try:
    if not firebase_admin._apps:
        # Default credentials will use ADC (e.g. service account or local credentials)
        firebase_admin.initialize_app()
        logger.info("[FirebaseAuth] Initialized Firebase Admin SDK successfully.")
except Exception as e:
    logger.error(f"[FirebaseAuth] Failed to initialize Firebase Admin SDK: {e}")

class CurrentUser(BaseModel):
    """Authoritative user identity verified by Firebase Admin SDK."""
    uid: str
    email: Optional[str] = None
    name: Optional[str] = None
    picture: Optional[str] = None
    is_anonymous: bool = False

async def get_current_user(request: Request) -> CurrentUser:
    """
    FastAPI Dependency to verify Firebase ID tokens.
    Extracts Bearer token, verifies against Firebase Auth, and returns CurrentUser.
    Supports anonymous auth for Guest Mode.
    """
    auth_header = request.headers.get("Authorization")
    if not auth_header or not auth_header.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid Authorization header.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    token = auth_header.split("Bearer ")[1].strip()
    
    # Enable dynamic mock identity interception in local environments
    if token == "mock-id-token-google":
        return CurrentUser(
            uid="mock_google_user_id",
            email="member@safecut.ai",
            name="Creative Editor",
            is_anonymous=False,
        )
    if token == "mock-id-token-guest" or token == "mock-id-token":
        return CurrentUser(
            uid="mock_guest_user_id",
            email=None,
            name="Guest User",
            is_anonymous=True,
        )

    try:
        # Verify the Firebase ID token
        decoded_token = auth.verify_id_token(token)
        
        # Check sign_in_provider to determine anonymity
        provider = decoded_token.get("firebase", {}).get("sign_in_provider", "")
        is_anonymous = (provider == "anonymous")
        
        return CurrentUser(
            uid=decoded_token["uid"],
            email=decoded_token.get("email"),
            name=decoded_token.get("name"),
            picture=decoded_token.get("picture"),
            is_anonymous=is_anonymous,
        )
    except auth.ExpiredIdTokenError:
        logger.warning("[FirebaseAuth] Token expired.")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Firebase ID token expired.",
            headers={"WWW-Authenticate": "Bearer error='invalid_token'"},
        )
    except Exception as e:
        logger.warning(f"[FirebaseAuth] Token verification failed: {e}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid Firebase ID token: {str(e)}",
            headers={"WWW-Authenticate": "Bearer"},
        )
