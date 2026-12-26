"""Tables. SQLite on your laptop, Postgres in production (set DATABASE_URL)."""
import os
from datetime import datetime, timezone

from sqlalchemy import JSON, ForeignKey, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

url = os.getenv("DATABASE_URL", "sqlite:///twiggy.db")
if url.startswith("postgresql://"):
    url = url.replace("postgresql://", "postgresql+psycopg://", 1)
engine = create_engine(url, pool_pre_ping=True)  # Neon drops idle connections
Session = sessionmaker(engine, expire_on_commit=False)


def now() -> datetime:
    # Naive UTC, so SQLite and Postgres compare times the same way.
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(unique=True)
    password_hash: Mapped[str]
    token_hash: Mapped[str] = mapped_column(index=True)
    diet: Mapped[str]
    allergens: Mapped[list] = mapped_column(JSON, default=list)
    city: Mapped[str] = mapped_column(default="")
    address: Mapped[str] = mapped_column(default="")
    budget: Mapped[int] = mapped_column(default=500)
    lat: Mapped[float | None]
    lng: Mapped[float | None]


class Restaurant(Base):
    __tablename__ = "restaurants"
    id: Mapped[str] = mapped_column(primary_key=True)
    name: Mapped[str]
    city: Mapped[str]
    description: Mapped[str] = mapped_column(default="")  # UNTRUSTED text
    is_open: Mapped[bool] = mapped_column(default=True)
    cuisine: Mapped[str] = mapped_column(default="")
    lat: Mapped[float] = mapped_column(default=0)
    lng: Mapped[float] = mapped_column(default=0)
    rating: Mapped[float] = mapped_column(default=0)


class Dish(Base):
    __tablename__ = "dishes"
    id: Mapped[str] = mapped_column(primary_key=True)
    restaurant_id: Mapped[str] = mapped_column(ForeignKey("restaurants.id"))
    name: Mapped[str]
    price: Mapped[int]
    food_type: Mapped[str]  # veg | egg | nonveg
    jain: Mapped[bool] = mapped_column(default=False)
    allergens: Mapped[list] = mapped_column(JSON, default=list)
    spice_level: Mapped[int] = mapped_column(default=0)
    prep_minutes: Mapped[int] = mapped_column(default=15)
    rating: Mapped[float] = mapped_column(default=0)


class CartItem(Base):
    __tablename__ = "cart_items"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    dish_id: Mapped[str] = mapped_column(ForeignKey("dishes.id"), primary_key=True)
    qty: Mapped[int]


class Confirmation(Base):
    __tablename__ = "confirmations"
    id: Mapped[str] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    cart_hash: Mapped[str]
    expires_at: Mapped[datetime]
    used: Mapped[bool] = mapped_column(default=False)


class Order(Base):
    __tablename__ = "orders"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    items: Mapped[list] = mapped_column(JSON)
    total: Mapped[int]
    placed_at: Mapped[datetime] = mapped_column(default=now)
    cancelled: Mapped[bool] = mapped_column(default=False)


class ChatState(Base):
    __tablename__ = "chat_states"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    history: Mapped[list] = mapped_column(JSON, default=list)
    pending: Mapped[dict | None] = mapped_column(JSON)  # preview awaiting a yes


def init_db():
    Base.metadata.create_all(engine)
