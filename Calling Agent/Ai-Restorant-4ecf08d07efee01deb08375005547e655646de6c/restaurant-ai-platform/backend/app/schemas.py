from decimal import Decimal
from pydantic import BaseModel, Field

class ChatRequest(BaseModel):
    restaurant_id: int | None = Field(default=None, strict=True, gt=0)
    message: str = Field(min_length=1, max_length=2000)
    customer_key: str = Field(default="demo-customer", max_length=120)
    provider_message_id: str | None = Field(default=None, strict=True, min_length=1, max_length=200)

class OrderLineInput(BaseModel):
    item_id: int
    quantity: int = Field(ge=1, le=50)
    size: str | None = None
    addons: list[str] = []

class OrderCreate(BaseModel):
    restaurant_id: int | None = Field(default=None, strict=True, gt=0)
    customer_name: str = Field(default="Demo Customer", max_length=120)
    customer_phone: str = Field(default="", max_length=40)
    fulfillment: str = "pickup"
    address: str = Field(default="", max_length=500)
    lines: list[OrderLineInput] = Field(min_length=1, max_length=30)

class StatusUpdate(BaseModel):
    status: str

class CategoryCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)


class MenuItemWrite(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    description: str = ""
    price: float
    category_id: int = 1
    sizes: dict = {}
    available: bool = True

class MenuItemUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=160)
    description: str | None = None
    price: float | None = None
    category_id: int | None = None
    sizes: dict | None = None
    available: bool | None = None

class DealCreate(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    description: str = ""
    price: float
    items_snapshot: list = []

class RestaurantUpdate(BaseModel):
    name: str | None = Field(default=None, max_length=160)
    phone: str | None = Field(default=None, max_length=40)
    address: str | None = Field(default=None, max_length=500)
    delivery_fee: float | None = None
    access_code: str | None = Field(default=None, min_length=4, max_length=40)


class PasskeyChange(BaseModel):
    current_code: str = Field(min_length=3, max_length=40)
    new_code: str = Field(min_length=4, max_length=40)


class AccessLogin(BaseModel):
    code: str = Field(min_length=3, max_length=40)


class RestaurantCreate(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    access_code: str = Field(min_length=4, max_length=40)
    phone: str = ""
    address: str = ""
    delivery_fee: float = 0


class PhotoCaption(BaseModel):
    caption: str = Field(default="", max_length=160)

class ConversationReply(BaseModel):
    # Count Unicode code points, matching the gateway's string iterator.
    message: str = Field(min_length=1, max_length=2000)

class HandoffUpdate(BaseModel):
    handoff: bool
