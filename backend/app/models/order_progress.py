from pydantic import BaseModel, Field, field_validator


class OrderProgressCreate(BaseModel):
    note: str = Field(min_length=1, max_length=1000)

    @field_validator("note")
    @classmethod
    def strip_note(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Progress update cannot be blank")
        return value
