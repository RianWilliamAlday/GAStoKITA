from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import HTMLResponse
from sqlmodel import Session, select
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from pydantic import BaseModel, EmailStr
from db.database import get_session, User, UserRole
from services.auth import hash_password, verify_password, create_access_token, get_current_user, require_admin
import os, secrets, time, html
from urllib.parse import urlencode
import httpx
from dotenv import load_dotenv
load_dotenv()

router = APIRouter(prefix="/api/auth", tags=["auth"])

class AdminLoginRequest(BaseModel):
    email: EmailStr
    password: str

class EmployeeLoginRequest(BaseModel):
    email: EmailStr
    password: str

class CreateAccountRequest(BaseModel):
    name: str
    email: EmailStr
    password: str
    role: UserRole

class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str
    name: str
    user: dict | None = None

class RegisterRequest(BaseModel):
    name: str
    email: EmailStr
    password: str
    role: UserRole = UserRole.EMPLOYEE

@router.post("/admin/login", response_model=TokenResponse)
def admin_login(data: AdminLoginRequest, session: Session = Depends(get_session)):
    admin = session.exec(
        select(User).where(User.email == data.email, User.role == UserRole.ADMIN)
    ).first()
    if not admin:
        raise HTTPException(401, "Invalid email or password")
    if not verify_password(data.password, admin.password_hash):
        raise HTTPException(401, "Invalid email or password")
    token = create_access_token({"sub": admin.id, "role": admin.role})
    return TokenResponse(
        access_token=token, 
        role=admin.role, 
        name=admin.name,
        user={"id": admin.id, "name": admin.name, "role": admin.role, "email": admin.email}
    )

@router.post("/employee/login", response_model=TokenResponse)
def employee_login(data: EmployeeLoginRequest, session: Session = Depends(get_session)):
    user = session.exec(select(User).where(User.email == data.email)).first()
    if not user or user.role != UserRole.EMPLOYEE:
        raise HTTPException(401, "Invalid email or password")
    if not verify_password(data.password, user.password_hash):
        raise HTTPException(401, "Invalid email or password")
    if not user.is_active:
        raise HTTPException(403, "Account disabled")
    token = create_access_token({"sub": user.id, "role": user.role})
    return TokenResponse(
        access_token=token, 
        role=user.role, 
        name=user.name,
        user={"id": user.id, "name": user.name, "email": user.email, "role": user.role}
    )

@router.post("/refresh", response_model=TokenResponse)
def refresh_token(current_user: User = Depends(get_current_user)):
    new_token = create_access_token({"sub": current_user.id, "role": current_user.role})
    return TokenResponse(
        access_token=new_token,
        role=current_user.role,
        name=current_user.name,
        user={"id": current_user.id, "name": current_user.name, "email": current_user.email, "role": current_user.role}
    )

@router.post("/create-account", response_model=TokenResponse)
def create_account(
    data: CreateAccountRequest,
    session: Session = Depends(get_session),
    current_user: User = Depends(require_admin)
):
    if data.role == UserRole.ADMIN:
        existing_admin = session.exec(select(User).where(User.role == UserRole.ADMIN)).first()
        if existing_admin:
            raise HTTPException(400, "Admin already exists")
    if data.role == UserRole.EMPLOYEE:
        if session.exec(select(User).where(User.email == data.email)).first():
            raise HTTPException(400, "Email already registered")
    user = User(
        name=data.name,
        email=data.email if data.role == UserRole.EMPLOYEE else None,
        password_hash=hash_password(data.password),
        role=data.role
    )
    session.add(user)
    session.commit()
    session.refresh(user)
    token = create_access_token({"sub": user.id, "role": user.role})
    return TokenResponse(access_token=token, role=user.role, name=user.name)

@router.post("/register", response_model=TokenResponse)
def register_user(data: RegisterRequest, session: Session = Depends(get_session)):
    existing_user = session.exec(select(User).where(User.email == data.email)).first()
    if existing_user:
        raise HTTPException(status_code=400, detail="Email address is already registered.")

    if data.role == UserRole.ADMIN:
        existing_admin = session.exec(select(User).where(User.role == UserRole.ADMIN)).first()
        if existing_admin:
            raise HTTPException(status_code=400, detail="An admin account already exists in the system.")

    new_user = User(
        name=data.name,
        email=data.email,
        password_hash=hash_password(data.password),
        role=data.role,
        is_active=True
    )
    session.add(new_user)
    session.commit()
    session.refresh(new_user)

    token = create_access_token({"sub": new_user.id, "role": new_user.role})
    return TokenResponse(
        access_token=token,
        role=new_user.role,
        name=new_user.name,
        user={"id": new_user.id, "name": new_user.name, "email": new_user.email, "role": new_user.role}
    )

@router.get("/me")
def get_me(current_user: User = Depends(get_current_user)):
    return {
        "id": current_user.id,
        "name": current_user.name,
        "email": current_user.email,
        "role": current_user.role
    }

@router.post("/users/{user_id}/deactivate")
def deactivate_user(
    user_id: int,
    session: Session = Depends(get_session),
    current_user: User = Depends(require_admin),
):
    target = session.get(User, user_id)
    if not target:
        raise HTTPException(404, "User not found")
    if target.id == current_user.id:
        raise HTTPException(400, "You cannot deactivate your own account")
    if target.role == UserRole.ADMIN:
        raise HTTPException(400, "Admin accounts cannot be deactivated")
    if not target.is_active:
        return {"id": target.id, "name": target.name, "active": False, "message": "Account already deactivated"}

    target.is_active = False
    session.add(target)
    session.commit()
    session.refresh(target)
    return {"id": target.id, "name": target.name, "active": target.is_active, "message": "Account deactivated"}

@router.post("/users/{user_id}/reactivate")
def reactivate_user(
    user_id: int,
    session: Session = Depends(get_session),
    current_user: User = Depends(require_admin),
):
    target = session.get(User, user_id)
    if not target:
        raise HTTPException(404, "User not found")
    target.is_active = True
    session.add(target)
    session.commit()
    session.refresh(target)
    return {"id": target.id, "name": target.name, "active": target.is_active, "message": "Account reactivated"}

@router.delete("/users/{user_id}")
def delete_user(
    user_id: int,
    session: Session = Depends(get_session),
    current_user: User = Depends(require_admin),
):
    target = session.get(User, user_id)
    if not target:
        raise HTTPException(404, "User not found")
    if target.id == current_user.id:
        raise HTTPException(400, "You cannot delete your own account")
    if target.role == UserRole.ADMIN:
        raise HTTPException(400, "Admin accounts cannot be deleted")

    name = target.name
    try:
        session.delete(target)
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(
            409, "This account has linked records (e.g. sales) and can't be deleted. Deactivate it instead."
        )
    return {"id": user_id, "name": name, "message": "Account deleted"}