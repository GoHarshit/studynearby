from pydantic import BaseModel, Field, field_validator


class HelperRatingCreate(BaseModel):
    score: int = Field(ge=1, le=5)
    comment: str | None = Field(default=None, max_length=1000)

    @field_validator("comment")
    @classmethod
    def normalize_comment(cls, value):
        if value is None:
            return None
        value = value.strip()
        return value or None
