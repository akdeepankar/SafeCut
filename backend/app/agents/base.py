from abc import ABC, abstractmethod
from typing import Optional
from app.config.settings import settings
from app.config.logging import get_logger
from app.agents.interfaces import AgentContext, AgentExecutionResult

logger = get_logger(__name__)


class BaseAgent(ABC):
    """
    Base agent class designed to integrate with Google ADK (Agent Development Kit)
    and Gemini on Google Cloud Vertex AI / AI Studio.
    """

    def __init__(self, name: str, model: Optional[str] = None):
        self.name = name
        self.model = model or settings.GEMINI_MODEL
        self.project_id = settings.GCP_PROJECT_ID
        self.location = settings.GCP_LOCATION

    @abstractmethod
    async def execute(self, context: AgentContext) -> AgentExecutionResult:
        """Executes the agent's core reasoning and tool calling workflow."""
        pass
