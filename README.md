# DXcheck — AI-Assisted Dependency Review

DXcheck is a self-hosted backend service that automates software dependency reviews in GitHub pull requests for Python codebases

It generates and compares CycloneDX Software Bills of Materials (SBOMs) across Git revisions and produces human-readable reviews of dependency changes using an LLM inference gateway.

## Key features

- Static SBOM generation from Python lockfiles without installing untrusted project dependencies.
- Structural change detection.
- Asynchronous job processing through a bounded task queue and background worker.
- AI-assisted dependency change summarization through a self-hosted LiteLLM gateway.
- Secretless GitHub authentication using OpenID Connect (OIDC).
- Repository level resource authorization.
- Reusable GitHub Actions workflow for automated review submission, polling and PR commenting.

## Design 

DXcheck separates deterministic dependency analysis from probabilistic LLM inference. Dependency changes are calculated programmatically.
Backed is independent of GitHub-specific communication logic and upstream LLM providers, enabling modular testing and centralized inference.
