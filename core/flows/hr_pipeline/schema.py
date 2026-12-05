from typing import Optional, Dict

from pydantic import BaseModel


class HrPipelineState(BaseModel):

    candidate_id:Optional[int] = None
    job_position_id:Optional[int] = None

    #inputs
    candidate_resume: str = ""
    job_title: str = ""
    job_description: str = ""
    required_skills: str = ""


    #outputs
    screening_output: Dict= {}
    interview_output: Optional[Dict]= {}
    final_output: Dict= {}
