from typing import Protocol
from models import LLMResponse

## LLM client interface
class ILLM_client(Protocol):

    def generate(self, prompt: str, system_prompt: str) -> LLMResponse:
        ...
