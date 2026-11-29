# Ordinary Responses streaming investigation — 2026-11-29

## Observed deployment

Remote/local main and the deployed image were reconciled to
`0fa01ce739b667f0bbe5de8c7ac7e0d748e96c00` (merged PR #405). This is a
manual, focused follow-up; the stale `oap/active` pointer names the already
resolved objective-229 work, and no new OAP activation was requested.
Unrelated checkouts, untracked files and open PRs were preserved.

The owner authorized the existing request-capture facility and another agent
sent exactly one short controlled request at 17:52:46–17:52:48 UTC. The matched
complete incoming capture had only `input`, `model`, `reasoning`, `store`, and
`stream`: one text user message, low effort, `store=false`, `stream=true`,
and no tools or replay references. It selected the server-side pinned
`codex-0.162-responses-v1` module, revision 16, despite having no Codex tool
declaration. The route was `qwen3.8-27b-V100-repaired` through
`configured-upstream-llm` version 1 and `responses-passthrough-v1` revision 1.

The correlated normal diagnostic records HTTP 200 followed by stream failure,
source `responses_stream_failure`, code `responses_stream_event_not_supported`.
The consumer saw created, in-progress, then failed. The deployed ordinary
profile dispatches to the minimal created/in-progress/text-delta/completed
whitelist when no client tool lifecycle is requested. Standard message and
reasoning lifecycle events cannot pass that path. Reproducing those valid
events through the actual API with the deployed validator confirms this gap.

## Important evidence limit

The established facility captures incoming requests and module provenance,
not upstream SSE payloads. The controlled request's first rejected upstream
event and its exact fields were **not captured**. Earlier direct-backend
observations of `response.output_item.added` are separate evidence, not a
trace of this request. No claim is made that the captured request proves that
specific first rejected event. The confirmed failure classification and
ordinary-profile dispatch are distinguished from the synthetic event-level
reproduction.

## Correction and validation

The candidate adds independent ordinary message/visible-reasoning lifecycle
validation under the existing text/streaming grants. It leaves Codex tools,
hosted authority, opaque replay, credentials, model servers and repair proxy
configuration unchanged. It neither invents tools nor changes/buffers a
request into non-streaming operation. Forwarded accepted event bytes remain
the provider's bytes, including inert original-text/edit metadata.

Tests cover the API routing/stream/accounting boundary, the installed official
OpenAI client consumer, message/content/summary reasoning variants, malformed
and truncated lifecycles, undeclared function/custom/hosted output, cancellation,
usage-backed incomplete terminals and finalization failures. Synthetic repair
edits have exact valid spans; forwarding equality verifies their integrity.
Real PostgreSQL tests exercise revision-16 no-tool requests through the real
pass-through and native adapters over mocked SSE, asserting unchanged wire,
settlement once and no new replay references. Existing Codex streaming and
replay/accounting tests remain part of focused regression coverage.

These tests make no upstream inference calls and do not qualify every provider
dialect. Full CI caught an omitted output-limit variant in the initial focused
selection: vLLM may use `response.completed` with `status=incomplete`. The
ordinary validator now classifies termination by the validated status/reason,
preserving both wire spellings. API regressions cover both spellings with
closed and partially generated items; tool-authority attributes cannot be
smuggled into ordinary output through extension fields. The existing complete
output-limit regression file is included in the follow-up verification.
The PR head/checks identify the final tested implementation and counts.
Deployment requires separate owner authorization, followed by one further
short sequential owner-coordinated end-to-end test. The actual repaired
backend's complete lifecycle/metadata sequence remains a live verification
limitation until that test.

The diagnostic window was finite, verified-key-filtered and explicitly stopped.
The raw capture session was cleaned, the temporary capture API was drained and
removed, and the original capture-disabled deployment configuration restored.
Only content-free investigation facts were retained locally. No captured
credentials, request text, response content, opaque identifiers or media were
committed. No diagnostic hook was added to production source.
