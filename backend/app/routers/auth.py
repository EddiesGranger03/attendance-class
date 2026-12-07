import json
from datetime import timedelta
from typing import Any, Dict, Tuple
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import get_db
from app.core.security import get_password_hash, verify_password, create_access_token
from app.deps import get_current_user
from app.models.user import User
from app.schemas.auth import UserCreate, UserLogin, UserResponse, Token

router = APIRouter(prefix="/auth", tags=["Xác thực Giáo viên"])


@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def register(user_in: UserCreate, db: Session = Depends(get_db)) -> Any:
    """Đăng ký tài khoản giáo viên mới."""
    user = db.query(User).filter(User.email == user_in.email.lower().strip()).first()
    if user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email này đã tồn tại trong hệ thống. Vui lòng chọn địa chỉ email khác hoặc chuyển sang Đăng Nhập."
        )
    
    new_user = User(
        email=user_in.email.lower().strip(),
        full_name=user_in.full_name.strip(),
        hashed_password=get_password_hash(user_in.password)
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    return new_user


_FORM_CONTENT_TYPES: Tuple[str, ...] = (
    "application/x-www-form-urlencoded",
    "multipart/form-data",
)

# Mô tả request body cho OpenAPI (vì body được đọc thủ công từ Request).
_LOGIN_OPENAPI_EXTRA: Dict[str, Any] = {
    "requestBody": {
        "required": True,
        "content": {
            "application/json": {"schema": UserLogin.model_json_schema()},
            "application/x-www-form-urlencoded": {
                "schema": {
                    "type": "object",
                    "required": ["username", "password"],
                    "properties": {
                        "username": {"type": "string", "description": "Email đăng nhập"},
                        "password": {"type": "string", "format": "password"},
                    },
                }
            },
        },
    }
}


async def get_login_credentials(request: Request) -> Tuple[str, str]:
    """Trích xuất (email, password) từ request login.

    Hỗ trợ hai định dạng trên cùng một endpoint:
    - OAuth2 form-data (``username``/``password``) do Swagger "Authorize" gửi.
    - JSON body theo schema ``UserLogin`` (``email``/``password``).

    Trả về email đã lowercase và password. Raise 400 nếu thiếu thông tin,
    ``RequestValidationError`` (422) nếu JSON không hợp lệ.
    """
    content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()

    if content_type in _FORM_CONTENT_TYPES:
        form = await request.form()
        username = form.get("username")
        password = form.get("password")
        if not isinstance(username, str) or not isinstance(password, str) or not username or not password:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Vui lòng cung cấp email và mật khẩu."
            )
        return username.lower().strip(), password

    body = await request.body()
    if not body:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Vui lòng cung cấp email và mật khẩu."
        )
    try:
        payload = json.loads(body)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise RequestValidationError(
            [{"type": "json_invalid", "loc": ("body",), "msg": "JSON decode error", "input": {}, "ctx": {"error": str(exc)}}]
        ) from exc
    try:
        user_in = UserLogin.model_validate(payload)
    except ValidationError as exc:
        raise RequestValidationError(
            [{**err, "loc": ("body", *err.get("loc", ()))} for err in exc.errors(include_url=False)]
        ) from exc
    return user_in.email.lower(), user_in.password


@router.post("/login", response_model=Token, openapi_extra=_LOGIN_OPENAPI_EXTRA)
def login(
    credentials: Tuple[str, str] = Depends(get_login_credentials),
    db: Session = Depends(get_db)
) -> Any:
    """Đăng nhập lấy JWT access token (hỗ trợ cả JSON body lẫn OAuth2 Form Swagger)."""
    email, password = credentials

    user = db.query(User).filter(User.email == email).first()
    if not user or not verify_password(password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Email hoặc mật khẩu không chính xác."
        )

    access_token_expires = timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    token = create_access_token(subject=user.id, expires_delta=access_token_expires)

    return {
        "access_token": token,
        "token_type": "bearer",
        "user": user
    }


@router.get("/me", response_model=UserResponse)
def get_me(current_user: User = Depends(get_current_user)) -> Any:
    """Lấy thông tin giáo viên đang đăng nhập."""
    return current_user
