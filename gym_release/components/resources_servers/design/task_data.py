from pydantic import BaseModel


class TaskData(BaseModel):
    design_id: str
