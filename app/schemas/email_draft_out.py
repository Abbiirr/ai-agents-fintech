from pydantic import BaseModel

class EmailDraftOut(BaseModel):
    body: str
