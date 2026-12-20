from typing import Literal
from pydantic import BaseModel, Field, field_validator, model_validator

PROVINCES = (
    "Punjab",
    "Sindh",
    "Khyber Pakhtunkhwa",
    "Balochistan",
    "Gilgit Baltistan",
    "Azad Kashmir",
    "Islamabad",
)

ProvinceType = Literal[
    "Punjab",
    "Sindh",
    "Khyber Pakhtunkhwa",
    "Balochistan",
    "Gilgit Baltistan",
    "Azad Kashmir",
    "Islamabad",
]

EmergencyType = Literal[
    "Flood",
    "Trapped People",
    "Medical Emergency",
    "Infrastructure Damage",
    "Other",
]

WORKFLOW_STATUSES = (
    "Received",
    "Under Assessment",
    "Prioritized",
    "Awaiting Approval",
    "Response Initiated",
    "Partially Completed",
    "Resolved",
)

ALLOWED_NEEDS = {
    "Rescue boat",
    "Medical assistance",
    "Food",
    "Drinking water",
    "Shelter",
    "Rescue team",
    "Evacuation",
    "Ambulance",
}


class EmergencyReport(BaseModel):
    reporter_name: str = Field(min_length=2, max_length=100)
    contact_info: str | None = Field(default=None, max_length=120)
    province: ProvinceType
    district: str = Field(min_length=2, max_length=100)
    tehsil_village: str | None = Field(default=None, max_length=120)
    location: str = Field(min_length=2, max_length=200)
    people_affected: int = Field(gt=0, le=100000)
    children: int = Field(default=0, ge=0, le=100000)
    elderly: int = Field(default=0, ge=0, le=100000)
    people_injured: int = Field(default=0, ge=0, le=100000)
    emergency_type: EmergencyType
    needs: list[str] = Field(default_factory=list, max_length=15)
    description: str = Field(min_length=5, max_length=1500)
    idempotency_key: str | None = Field(default=None, max_length=128)

    @field_validator("reporter_name", "district", "location", "description")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be empty or whitespace only.")
        return cleaned

    @field_validator("contact_info", "tehsil_village", "idempotency_key")
    @classmethod
    def strip_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None

    @field_validator("needs")
    @classmethod
    def validate_needs(cls, values: list[str]) -> list[str]:
        cleaned = []
        seen = set()
        for item in values:
            text = item.strip()
            if not text:
                continue
            if text not in ALLOWED_NEEDS:
                raise ValueError(f"Unsupported assistance category: {text}")
            if text not in seen:
                seen.add(text)
                cleaned.append(text)
        return cleaned

    @model_validator(mode="after")
    def validate_population_counts(self):
        if self.children + self.elderly > self.people_affected:
            raise ValueError("Children and elderly counts cannot exceed total people affected.")
        if self.people_injured > self.people_affected:
            raise ValueError("Injured people cannot exceed total people affected.")
        return self


class TrackReportRequest(BaseModel):
    incident_id: str = Field(min_length=4, max_length=32)
    tracking_token: str = Field(min_length=8, max_length=128)

    @field_validator("incident_id")
    @classmethod
    def normalize_incident_id(cls, value: str) -> str:
        return value.strip().upper()

    @field_validator("tracking_token")
    @classmethod
    def strip_token(cls, value: str) -> str:
        return value.strip()


class VerificationUpdate(BaseModel):
    team_arrived: bool = False
    medical_support_delivered: bool = False
    food_delivered: bool = False
    people_accounted_for: bool = False
    outstanding_requirements: str | None = Field(default=None, max_length=1000)
    notes: str | None = Field(default=None, max_length=1000)
    is_simulated: bool = True

    @field_validator("outstanding_requirements", "notes")
    @classmethod
    def clean_optional_verification_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


StatusLiteral = Literal[
    "Received",
    "Under Assessment",
    "Prioritized",
    "Awaiting Approval",
    "Response Initiated",
    "Partially Completed",
    "Resolved",
]


class IncidentStatusUpdate(BaseModel):
    status: StatusLiteral
    reason: str | None = Field(default=None, max_length=500)

    @field_validator("reason")
    @classmethod
    def clean_reason(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class InternalNoteCreate(BaseModel):
    note: str = Field(min_length=2, max_length=2000)

    @field_validator("note")
    @classmethod
    def clean_note(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 2:
            raise ValueError("Note must contain at least 2 characters.")
        return cleaned


class PublicUpdateCreate(BaseModel):
    message: str = Field(min_length=3, max_length=1000)

    @field_validator("message")
    @classmethod
    def clean_message(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("Public update must contain at least 3 characters.")
        return cleaned
