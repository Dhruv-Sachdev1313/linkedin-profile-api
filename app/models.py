from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.profile_url import parse_linkedin_profile_url


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PartialDate(StrictModel):
    year: int | None = None
    month: int | None = Field(default=None, ge=1, le=12)
    day: int | None = Field(default=None, ge=1, le=31)


class DateRange(StrictModel):
    start: PartialDate | None = None
    end: PartialDate | None = None
    is_current: bool = False


class ProfileImage(StrictModel):
    url: str
    width: int | None = None
    height: int | None = None


class Experience(StrictModel):
    title: str
    company_name: str | None = None
    employment_type: str | None = None
    location: str | None = None
    description: str | None = None
    date_range: DateRange | None = None
    company_linkedin_url: str | None = None


class Education(StrictModel):
    school_name: str
    degree_name: str | None = None
    field_of_study: str | None = None
    description: str | None = None
    date_range: DateRange | None = None
    school_linkedin_url: str | None = None


class Skill(StrictModel):
    name: str
    endorsement_count: int | None = None


class Certification(StrictModel):
    name: str
    authority: str | None = None
    license_number: str | None = None
    credential_url: str | None = None
    date_range: DateRange | None = None


class Language(StrictModel):
    name: str
    proficiency: str | None = None


class LinkedInProfile(StrictModel):
    linkedin_url: str
    public_identifier: str
    linkedin_urn: str | None = None
    first_name: str | None = None
    last_name: str | None = None
    full_name: str
    headline: str | None = None
    location: str | None = None
    about: str | None = None
    profile_images: list[ProfileImage] = Field(default_factory=list)
    experience: list[Experience] = Field(default_factory=list)
    education: list[Education] = Field(default_factory=list)
    skills: list[Skill] = Field(default_factory=list)
    certifications: list[Certification] = Field(default_factory=list)
    languages: list[Language] = Field(default_factory=list)
    fetched_at: datetime


class ProfileRequest(StrictModel):
    profile_url: str

    @field_validator("profile_url")
    @classmethod
    def validate_profile_url(cls, value: str) -> str:
        parse_linkedin_profile_url(value)
        return value


class ResponseMeta(StrictModel):
    request_id: str
    cached: bool


class ProfileResponse(StrictModel):
    data: LinkedInProfile
    meta: ResponseMeta


class HealthResponse(StrictModel):
    status: str
    linkedin_configured: bool


class ErrorDetail(StrictModel):
    code: str
    message: str
    request_id: str


class ErrorResponse(StrictModel):
    error: ErrorDetail
