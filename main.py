import asyncio
import os
from datetime import datetime
from typing import Optional

from fastapi import (
    Depends,
    FastAPI,
    Form,
    HTTPException,
    Request,
    WebSocket,
    WebSocketDisconnect,
    status,
)
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware
from sqlalchemy.orm import Session

from app import auth, models
from app.auth import ensure_admin_user, get_current_user, require_admin, verify_password
from app.db import Base, SessionLocal, engine, get_db
from app.state import WorkspaceManager
from app.tiktok_worker import TikTokWorker

SECRET_KEY = os.environ.get("SECRET_KEY", os.urandom(32).hex())

app = FastAPI(title="TikTok Live Auction Leaderboard")
app.add_middleware(SessionMiddleware, secret_key=SECRET_KEY, https_only=False, same_site="lax")

Base.metadata.create_all(bind=engine)

workspace_manager = WorkspaceManager()
tiktok_worker = TikTokWorker(workspace_manager)

templates = Jinja2Templates(directory="templates")
overlay_templates = Jinja2Templates(directory="web")


@app.on_event("startup")
def init_admin():
    db = SessionLocal()
    try:
        ensure_admin_user(db)
    finally:
        db.close()


@app.middleware("http")
async def add_user_to_request(request: Request, call_next):
    request.state.user = None
    # Attach current user to request.state when session cookie is valid
    db = None
    try:
        db = SessionLocal()
        user_id = request.session.get("user_id")
        if user_id:
            user = db.query(models.User).filter(models.User.id == user_id).first()
            request.state.user = user
    except Exception:
        pass
    finally:
        if db is not None:
            try:
                db.close()
            except Exception:
                pass
    return await call_next(request)


@app.get("/", response_class=HTMLResponse)
def root(request: Request):
    if request.session.get("user_id"):
        return RedirectResponse(url="/dashboard")
    return RedirectResponse(url="/login")


@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    return templates.TemplateResponse("login.html", {"request": request, "error": None})


@app.post("/login")
def login(request: Request, email: str = Form(...), password: str = Form(...), db: Session = Depends(get_db)):
    user = auth.get_user_by_email(db, email)
    error: Optional[str] = None
    if not user or not verify_password(password, user.hashed_password):
        error = "Invalid email or password"
        return templates.TemplateResponse("login.html", {"request": request, "error": error}, status_code=400)
    request.session["user_id"] = user.id
    return RedirectResponse(url="/dashboard", status_code=status.HTTP_302_FOUND)


@app.get("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse(url="/login")


@app.get("/dashboard", response_class=HTMLResponse)
def dashboard(request: Request, db: Session = Depends(get_db), user: models.User = Depends(get_current_user)):
    overlay_url = f"/overlay/{user.workspace_token}"
    state = workspace_manager.get_state(user.workspace_token)
    workspace_manager.set_test_mode(user.workspace_token, user.test_mode_enabled)
    context = {
        "request": request,
        "user": user,
        "overlay_url": overlay_url,
        "state": state,
    }
    return templates.TemplateResponse("dashboard.html", context)


@app.post("/dashboard/tiktok")
async def set_tiktok_username(
    request: Request,
    username: str = Form(...),
    user: models.User = Depends(get_current_user),
):
    state = workspace_manager.get_state(user.workspace_token)
    state.tiktok_username = username.strip()
    await workspace_manager.send_state(user.workspace_token)
    return RedirectResponse(url="/dashboard", status_code=status.HTTP_302_FOUND)


@app.post("/dashboard/connect")
async def connect_tiktok(user: models.User = Depends(get_current_user)):
    state = workspace_manager.get_state(user.workspace_token)
    if not state.tiktok_username:
        raise HTTPException(status_code=400, detail="Set TikTok username first")
    await tiktok_worker.connect(user.workspace_token, state.tiktok_username)
    return RedirectResponse(url="/dashboard", status_code=status.HTTP_302_FOUND)


@app.post("/dashboard/start")
async def start_round(user: models.User = Depends(get_current_user)):
    await workspace_manager.start_round(user.workspace_token)
    return RedirectResponse(url="/dashboard", status_code=status.HTTP_302_FOUND)


@app.post("/dashboard/reset")
async def reset_round(user: models.User = Depends(get_current_user)):
    await workspace_manager.reset_round(user.workspace_token)
    return RedirectResponse(url="/dashboard", status_code=status.HTTP_302_FOUND)


@app.post("/dashboard/stop")
async def stop_listener(user: models.User = Depends(get_current_user)):
    await tiktok_worker.stop(user.workspace_token)
    return RedirectResponse(url="/dashboard", status_code=status.HTTP_302_FOUND)


@app.post("/dashboard/fake_gift")
async def fake_gift(
    request: Request,
    name: str = Form(...),
    coins: int = Form(...),
    user: models.User = Depends(get_current_user),
):
    if not user.test_mode_enabled:
        raise HTTPException(status_code=403, detail="Test mode disabled")
    state = workspace_manager.get_state(user.workspace_token)
    workspace_manager.set_test_mode(user.workspace_token, True)
    unique_id = f"test-{datetime.utcnow().timestamp()}"
    state.add_gift(name, coins, repeat_count=state.last_gift_repeats.get(unique_id, 0) + 1, unique_id=unique_id)
    await workspace_manager.send_state(user.workspace_token)
    return RedirectResponse(url="/dashboard", status_code=status.HTTP_302_FOUND)


@app.get("/admin", response_class=HTMLResponse)
def admin_panel(
    request: Request,
    db: Session = Depends(get_db),
    admin: models.User = Depends(require_admin),
):
    users = db.query(models.User).all()
    return templates.TemplateResponse("admin.html", {"request": request, "users": users})


@app.post("/admin/user")
def create_user(
    request: Request,
    email: str = Form(...),
    password: str = Form(...),
    role: str = Form("user"),
    test_mode_enabled: bool = Form(False),
    db: Session = Depends(get_db),
    admin: models.User = Depends(require_admin),
):
    existing = auth.get_user_by_email(db, email)
    if existing:
        return templates.TemplateResponse(
            "admin.html",
            {"request": request, "users": db.query(models.User).all(), "error": "User already exists"},
            status_code=400,
        )
    hashed = auth.get_password_hash(password)
    user = models.User(email=email, hashed_password=hashed, role=role, test_mode_enabled=test_mode_enabled)
    db.add(user)
    db.commit()
    return RedirectResponse(url="/admin", status_code=status.HTTP_302_FOUND)


@app.post("/admin/user/{user_id}/test-mode")
def toggle_test_mode(
    request: Request,
    user_id: int,
    enabled: bool = Form(False),
    db: Session = Depends(get_db),
    admin: models.User = Depends(require_admin),
):
    user = db.query(models.User).filter(models.User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    user.test_mode_enabled = enabled
    db.commit()
    workspace_manager.set_test_mode(user.workspace_token, enabled)
    return RedirectResponse(url="/admin", status_code=status.HTTP_302_FOUND)


@app.get("/overlay/{token}", response_class=HTMLResponse)
def overlay(request: Request, token: str, db: Session = Depends(get_db)):
    user = db.query(models.User).filter(models.User.workspace_token == token).first()
    if not user:
        raise HTTPException(status_code=404, detail="Workspace not found")
    workspace_manager.set_test_mode(token, user.test_mode_enabled)
    return overlay_templates.TemplateResponse("overlay.html", {"request": request, "token": token})


@app.websocket("/ws/{token}")
async def websocket_endpoint(websocket: WebSocket, token: str, db: Session = Depends(get_db)):
    user = db.query(models.User).filter(models.User.workspace_token == token).first()
    if not user:
        await websocket.close(code=status.WS_1008_POLICY_VIOLATION)
        return
    state = workspace_manager.get_state(token)
    workspace_manager.set_test_mode(token, user.test_mode_enabled)
    await workspace_manager.register_ws(token, websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        workspace_manager.unregister_ws(token, websocket)
    except Exception:
        workspace_manager.unregister_ws(token, websocket)


app.mount("/static", StaticFiles(directory="static"), name="static")
app.mount("/web", StaticFiles(directory="web"), name="web")
