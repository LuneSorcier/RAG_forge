# 03: M03 LLM and Embedding Engine

**What to build:** A deep AI engine module exposing two swappable ports: a provider-agnostic language model port supporting OpenAI-compatible cloud endpoints (Gemini, OpenAI, OpenRouter) and local Ollama with strict structured-JSON schema coercion and retries, plus a local offline CPU embedding port using `fastembed` defaulting to `intfloat/multilingual-e5-small` (384 dimensions) cached inside the portable runtime directory.

**Blocked by:** 01: M01 Quality Gate and Workspace Guard, 02: M02 Runtime Config and Observability

**Status:** ready-for-agent

- [ ] The language model port works seamlessly against OpenAI-compatible cloud adapters, local Ollama adapters, and a deterministic offline fake adapter, returning strictly validated typed responses and surfacing clear errors on malformed output after exhausting retries.
- [ ] The local embedding port runs offline on CPU without a GPU, caches model weights inside the relative runtime directory, and produces normalized 384-dimension float vectors for multilingual (English, Portuguese, Spanish) inputs.
- [ ] Cosine similarity between semantically related multilingual sentences measurably exceeds unrelated pairs in the deterministic offline acceptance check.
- [ ] Secrets used by cloud adapters are never written to logs or error payloads.
- [ ] Module passes its deterministic offline CLI acceptance test and clears the M01 quality gate.
