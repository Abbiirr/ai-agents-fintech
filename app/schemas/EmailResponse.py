from pydantic import BaseModel, Field, field_validator

class EmailResponse(BaseModel):
    subject: str
    body: str