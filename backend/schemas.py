from pydantic import BaseModel, EmailStr, Field


class UserCreate(BaseModel):
    name: str
    email: EmailStr
    password: str = Field(min_length=6)


class UserLogin(BaseModel):
    email: EmailStr
    password: str


class AdminCreate(BaseModel):
    name: str
    email: EmailStr
    password: str = Field(min_length=6)
    admin_secret: str


class JobCreate(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    description: str = Field(min_length=1)


class JobUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = Field(default=None, min_length=1)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str
    name: str
    user_id: int


class ResumeResponse(BaseModel):
    resume_id: int
    resume_number: int
    filename: str
    skills: list[str]
    uploaded_at: str | None = None


class JobResponse(BaseModel):
    job_id: int
    title: str
    description: str
    required_skills: list[str]
    created_at: str | None = None
