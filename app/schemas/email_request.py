from typing import List, Optional
from pydantic import BaseModel
from .field_item import FieldItem

class EmailRequest(BaseModel):
    items: List[FieldItem]
    customer_name: Optional[str] = "Customer"
    portal_link: Optional[str] = "https://example.com/profile"
    model: Optional[str] = None  # allow override
