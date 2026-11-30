import os 

## queueing/dequeueing parameters
Q_SIZE = int(os.environ.get("QUEUE_SIZE", "100"))
Q_PUT_TIMEOUT = int(os.environ.get("QUEUE_TIMEOUT"), "2")
JOB_TTL = int(os.environ.get("JOB_TTL"), 15)

## auth
OIDC_ISSUER = "https://token.actions.githubusercontent.com"
OIDC_AUDIENCE = os.environ["OIDC_AUDIENCE"]
OIDC_JWKS_URL = f"{OIDC_ISSUER}/.well-known/jwks"
ALLOWED_REPOSITORIES = frozenset(
    os.environ["ALLOWED_REPOSITORIES"].split(",")
)
TRUSTED_WORKFLOW = os.environ["TRUSTED_WORKFLOW"]

# llm gateway access 
LITELLM_BASE_URL = os.environ["LITELLM_BASE_URL"]
LITELLM_API_KEY = os.environ["LITELLM_API_KEY"]
LITELLM_MODEL = os.environ["LITELLM_MODEL"]