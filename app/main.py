"""HTTP API. Run: uvicorn app.main:app --reload  then open /docs"""
import asyncio
import hashlib
import json
import logging
import secrets
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select

from . import agent, llm, services
from .auth import sha, user_for_token
from .db import ChatState, Order, Session, User, init_db
from .mcp_server import mcp, mcp_app
from .seed import seed


@asynccontextmanager
async def lifespan(_app):
    init_db()
    seed()
    async with mcp.session_manager.run():
        yield


app = FastAPI(title="Twiggy Commerce API", lifespan=lifespan)


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    key = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"{salt.hex()}:{key.hex()}"


def db():
    with Session() as s:
        yield s


def current_user(authorization: str = Header(""), s=Depends(db)) -> User:
    user = user_for_token(s, authorization)
    if not user:
        raise HTTPException(401, "Missing or invalid token")
    return user


@app.exception_handler(services.Refused)
def refused(_request, exc):
    return JSONResponse({"error": str(exc)}, status_code=409)


class Profile(BaseModel):
    diet: Literal["veg", "jain", "eggetarian", "nonveg"]
    allergens: list[str] = []
    city: str = ""
    address: str = ""
    budget: int = Field(500, gt=0)
    lat: float | None = None
    lng: float | None = None


class Signup(Profile):
    email: str
    password: str = Field(min_length=8)


class Login(BaseModel):
    email: str
    password: str


def create_user(s, email: str, password: str, profile: Profile) -> str:
    token = secrets.token_urlsafe(32)
    s.add(User(email=email, password_hash=hash_password(password),
               token_hash=sha(token),
               **profile.model_dump(include=set(Profile.model_fields))))
    s.commit()
    return token


@app.post("/api/signup")
def signup(body: Signup, s=Depends(db)):
    if s.scalar(select(User).where(User.email == body.email.lower())):
        raise HTTPException(409, "Email already registered")
    return {"token": create_user(s, body.email.lower(), body.password, body)}


@app.post("/api/login")
def login(body: Login, s=Depends(db)):
    user = s.scalar(select(User).where(User.email == body.email.lower()))
    salt = bytes.fromhex(user.password_hash.split(":")[0]) if user else b"x" * 16
    attempt = hash_password(body.password, salt)
    if not user or not secrets.compare_digest(attempt, user.password_hash):
        raise HTTPException(401, "Wrong email or password")
    token = secrets.token_urlsafe(32)  # one active token per user
    user.token_hash = sha(token)
    s.commit()
    return {"token": token}


@app.post("/api/eval/token")
def eval_token(profile: Profile, s=Depends(db)):
    email = f"eval-{secrets.token_hex(8)}@test.local"
    return {"token": create_user(s, email, secrets.token_urlsafe(16), profile)}


class CartChange(BaseModel):
    dish_id: str
    qty: int = 1


class Place(BaseModel):
    confirmation_id: str
    confirm_high_value: bool = False


@app.get("/api/restaurants")
def restaurants(query: str = "", cuisine: str = "", veg_only: bool = False,
                max_price: int | None = None, min_rating: float = 0,
                max_eta_minutes: int | None = None, min_spice: int = 0,
                user=Depends(current_user), s=Depends(db)):
    return services.search_restaurants(s, user, query, cuisine, veg_only, max_price,
                                       min_rating, max_eta_minutes, min_spice)


@app.get("/api/restaurants/{restaurant_id}/menu")
def menu(restaurant_id: str, user=Depends(current_user), s=Depends(db)):
    return services.get_menu(s, user, restaurant_id)


@app.get("/api/cart")
def cart(user=Depends(current_user), s=Depends(db)):
    return services.view_cart(s, user)


@app.post("/api/cart")
def change_cart(body: CartChange, user=Depends(current_user), s=Depends(db)):
    return services.add_to_cart(s, user, body.dish_id, body.qty)


@app.post("/api/orders/preview")
def preview(user=Depends(current_user), s=Depends(db)):
    return services.preview_order(s, user)


@app.post("/api/orders")
def place(body: Place, user=Depends(current_user), s=Depends(db)):
    return services.place_order(s, user, body.confirmation_id, body.confirm_high_value)


@app.get("/api/orders/{order_id}")
def track(order_id: int, user=Depends(current_user), s=Depends(db)):
    return services.track_order(s, user, order_id)


@app.post("/api/orders/{order_id}/cancel")
def cancel(order_id: int, user=Depends(current_user), s=Depends(db)):
    return services.cancel_order(s, user, order_id)


STATIC = Path(__file__).resolve().parent.parent / "static"


@app.get("/")
def home():
    return FileResponse(STATIC / "index.html")


@app.get("/api/profile")
def get_profile(user=Depends(current_user)):
    return Profile.model_validate(user, from_attributes=True)


@app.put("/api/profile")
def put_profile(body: Profile, user=Depends(current_user), s=Depends(db)):
    for key, value in body.model_dump().items():
        setattr(user, key, value)
    s.commit()
    return body


def sse(event: dict) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"


class Message(BaseModel):
    message: str = Field(min_length=1, max_length=500)


@app.post("/api/chat")
async def chat(body: Message, authorization: str = Header(""), user=Depends(current_user)):
    token = authorization.partition(" ")[2].strip()

    async def events():
        try:
            async for event in agent.chat(user.id, token, body.message):
                yield sse(event)
        except llm.LLMError as e:
            logging.error("%s", e)
            yield sse({"type": "error", "message": "The assistant is busy. Please try again."})
        except Exception:
            logging.exception("chat failed")
            yield sse({"type": "error", "message": "Something went wrong. Please try again."})

    return StreamingResponse(events(), media_type="text/event-stream")


@app.delete("/api/chat")
def reset_chat(user=Depends(current_user), s=Depends(db)):
    state = s.get(ChatState, user.id)
    if state:
        s.delete(state)
        s.commit()
    return {"ok": True}


@app.get("/api/orders")
def orders(user=Depends(current_user), s=Depends(db)):
    ids = s.scalars(select(Order.id).where(Order.user_id == user.id).order_by(Order.id.desc()).limit(10))
    return [services.track_order(s, user, i) for i in ids]


@app.get("/api/orders/{order_id}/events")
async def order_events(order_id: int, user=Depends(current_user), s=Depends(db)):
    services.track_order(s, user, order_id)  # 409 if it is not this user's order

    async def events():
        last = None
        while last not in ("DELIVERED", "CANCELLED"):
            with Session() as fresh:
                order = services.track_order(fresh, user, order_id)
            if order["status"] != last:
                last = order["status"]
                yield sse({"type": "status", "order_id": order_id, "status": last})
            await asyncio.sleep(3)

    return StreamingResponse(events(), media_type="text/event-stream")


# Mounted last so the routes above win. Serves /mcp.
app.mount("/", mcp_app)
