from pydantic import BaseModel

class StorageObject(BaseModel):
    uri: str
    size: int = 0