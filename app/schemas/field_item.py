from typing import List
from pydantic import BaseModel, Field, field_validator

class FieldItem(BaseModel):
    field_name: str = Field(..., description="Machine field key, e.g. 'kyc_documents'")
    field_value: List[str] = Field(default_factory=list, description="Values for the field (empty => missing)")

    @field_validator("field_name")
    @classmethod
    def nonempty(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("field_name cannot be empty")
        return v
