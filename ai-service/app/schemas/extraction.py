from pydantic import BaseModel, Field

from app.schemas.common import TimeContextModel
from app.schemas.proposal import TaskProposal


class ExtractTasksRequest(TimeContextModel):
    student_id: str
    message: str


class ExtractTasksResponse(BaseModel):
    proposals: list[TaskProposal] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
