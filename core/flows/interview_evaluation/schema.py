
from typing import Dict, List, Optional

from pydantic import BaseModel, Field


class InterviewEvaluationState(BaseModel):

    session_id: Optional[int] = None

    # Inputs
    job_title: str = ""
    job_description: str = ""
    required_skills: str = ""
    screening_report: str = ""
    qa_pairs: List[Dict] = Field(default_factory=list)

    # Outputs
    evaluation_output: Dict = Field(default_factory=dict)
    final_output: Dict = Field(default_factory=dict)
