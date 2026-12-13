# Tribonian whole-document Chat Completions configuration

This example supports the described requirements of Andrej Sersen's custom
Tribonian application. It is not a versioned Tribonian client qualification.
Use the ordinary `/v1/chat/completions` endpoint and an explicitly configured
generic `openai_compatible` Qwen/vLLM provider, with the existing key, route,
pricing, and quota policies. It does not use a Codex client profile.

Replace `lan-qwen` in `chat-extensions.json` with the exact configured provider
slug. Supply its JSON content as the environment-backed setting:

```bash
export CHAT_COMPLETION_EXTENSIONS_JSON="$(cat examples/tribonian/chat-extensions.json)"
export CHAT_MAX_MESSAGE_CONTENT_BYTES=2097152
export HARD_MAX_INPUT_TOKENS=262144
export HARD_MAX_OUTPUT_TOKENS=32768
export DEFAULT_RATE_LIMIT_TOKENS_PER_MINUTE=1000000
```

Rate-limit admission includes estimated input plus the requested output budget.
The installation's 100,000-token/minute default can reject a single complete
document before it reaches the model. The example raises that default; an
explicit per-key policy still overrides it. Ensure that each key's configured
window can admit the whole request (short custom windows have a proportionally
smaller allowance) and that its total token/request quotas cover the workload.
Set upstream read timeouts for the expected prefill/generation duration too.

These are deployment-wide settings. For Docker Compose, put the same values
into the service environment for API and maintenance/worker processes, then
recreate them; exporting variables alone does not change existing containers.
Keep `DEFAULT_MAX_OUTPUT_TOKENS` small for auxiliary calls. For drafting,
Tribonian must explicitly send `max_tokens: 16000` or the supported equivalent;
when reasoning is enabled, request enough generation budget for both reasoning
and the final answer. The gateway clips requests above its configured hard
output ceiling. A 32,768 ceiling is a capacity candidate, not a guarantee of
16,000 final-answer tokens under unbounded reasoning.

The allowance validates and forwards only the declared shape. Both true and
false are accepted as `enable_thinking`; strings, numbers, missing required
fields, and undeclared nested fields are rejected. Only the exact listed
generic providers can receive it. More bounded generation fields and value
rules can be added through configuration without another source patch. The
same policy cannot replace core request fields or authorize provider tools.

The two-MiB content cap accommodates a 400,000-character Unicode message, but
does not enlarge the model's context. Match reverse-proxy body caps to the
serialized request, including JSON escaping. Text admission currently uses an
estimate of UTF-8 bytes divided by three, plus message/schema overhead. The
262,144 input ceiling above allows a typical 400,000-character text through
that estimate; it is not a model-context declaration. Count representative
documents with the served model's exact tokenizer and chat template. Actual
prompt tokens plus requested generated tokens must fit the backend's context.
A 131,072-token backend with 32,768 reserved for generation has at most 98,304
prompt tokens available. Use a larger-context model when a complete document
does not fit; the gateway does not truncate messages to make them fit.

Before a workload compatibility claim, pin the model, tokenizer, template,
vLLM build, gateway commit, and this configuration, then verify auxiliary
thinking-disabled requests, full representative documents, long opinions,
the application's streaming mode, and correlated terminal usage/quota rows.
Synthetic/mock tests and a short live completion are separate evidence from
that complete workload qualification. Use synthetic/public documents for
shareable evidence and record hashes rather than document text.
