from models import GraphDiff
import json
from dataclasses import asdict
from models import GraphDiff

def build_review_prompt(diff: GraphDiff) -> str:
    return f"""
    Review the following software dependency changes.
    Summarize component and dependency relationship changes.
    Do not invent vulnerabilities or unsupported security claims.

    Dependency changes:
    {json.dumps(asdict(diff), indent=2)}
    """

