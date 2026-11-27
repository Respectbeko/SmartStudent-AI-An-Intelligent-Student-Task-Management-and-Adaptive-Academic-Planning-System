from app.models import JobStatus  # ضعه في أعلى الملف مع باقي الـ imports


# --- Availability Schemas (Sprint 3) ---
class AvailabilitySlot(BaseModel):
    day_of_week: int = Field(..., ge=0, le=6, description="0=Monday .. 6=Sunday")
    start_time: str = Field(..., pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    end_time: str = Field(..., pattern=r"^([01]\d|2[0-3]):[0-5]\d$")

    @model_validator(mode="after")
    def check_time_order(self):
        if self.end_time <= self.start_time:
            raise ValueError("end_time must be after start_time")
        return self


class AvailabilityUpdateRequest(BaseModel):
    slots: List[AvailabilitySlot]


class AvailabilityResponse(AvailabilitySlot):
    model_config = ConfigDict(from_attributes=True)
    id: UUID


# --- Async Jobs Schemas (Sprint 3) ---
class JobResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    type: str
    status: JobStatus
    result_id: Optional[UUID] = None
    error_message: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    @field_serializer("created_at", "updated_at")
    def _ser_dt(self, v: datetime) -> str:
        return serialize_utc(v)


# --- Study Plan Schemas (Sprint 3 Contract) ---
class StudyPlanGenerateRequest(BaseModel):
    start_date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    end_date: str = Field(..., pattern=r"^\d{4}-\d{2}-\d{2}$")
    daily_study_minutes: int = Field(default=120, ge=15, le=960)
    task_ids: Optional[List[UUID]] = None  # null means all open tasks

    @model_validator(mode="after")
    def validate_date_range(self):
        start_dt = datetime.strptime(self.start_date, "%Y-%m-%d").date()
        end_dt = datetime.strptime(self.end_date, "%Y-%m-%d").date()
        if end_dt < start_dt:
            raise ValueError("end_date must be on or after start_date")
        if (end_dt - start_dt).days > 60:
            raise ValueError("Study plan range cannot exceed 60 days")
        return self


class StudySessionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    task_id: Optional[UUID]
    task_title: str
    course: Optional[str]
    session_date: str
    start_at: datetime
    end_at: datetime
    duration_minutes: int
    notes: Optional[str]
    is_completed: bool

    @field_serializer("start_at", "end_at")
    def _ser_dt(self, v: datetime) -> str:
        return serialize_utc(v)


class StudySessionUpdate(BaseModel):
    is_completed: bool


class UnscheduledTaskResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    task_id: Optional[UUID]
    task_title: str
    remaining_minutes: int
    reason: Optional[str] = None  # Nullable free text


class StudyPlanResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    student_id: UUID
    start_date: str
    end_date: str
    daily_study_minutes: int
    summary: Optional[str]
    created_at: datetime
    sessions: List[StudySessionResponse] = []
    unscheduled: List[UnscheduledTaskResponse] = []

    @field_serializer("created_at")
    def _ser_dt(self, v: datetime) -> str:
        return serialize_utc(v)
