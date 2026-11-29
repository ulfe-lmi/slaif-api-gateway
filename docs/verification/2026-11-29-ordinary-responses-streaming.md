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

## Follow-up: sparse producer lifecycle

PR #406 was merged and deployed as
`988fc533217d2051f1363f1f6e4855a79c9effe9`. An owner-controlled gateway
retest beginning at 20:17:47 UTC still failed after created/in-progress;
the retained failure diagnostic confirms this deployed revision and repaired
V100 route. Buffered control succeeded. The original synthetic lifecycles
missed the producer's sparse wire format.

The repair operator supplied a separate direct port-18023 observation beginning
at 20:20:21 UTC: output-item-added for visible reasoning has no `output_index`,
and reasoning deltas start without any part-added boundary and also omit that
index. These are absent fields, not explicit null values. The deployed
validator rejects the first item, and inferring only its index still rejects
the following delta. An older retained backend trace independently reproduces
both assumptions, but is not presented as this gateway request's upstream trace.

The operator subsequently supplied the complete 138-event structural sequence:
120 reasoning deltas; message part/text events without either index field;
seven empty answer deltas after corrected text; reasoning-item completion after
the answer deltas, omitting status and reasoning-text-done; and completed usage
67/131/198 with top-level timings and response-level `llm_language_repair`.
There is no `[DONE]` marker. The reproduction preserves all these shapes and
their ordering but replaces the abbreviated reasoning consistently with
synthetic text. It is not a claim that the original 138 raw frames were read
from a gateway capture. The supplied original/corrected sentence and exact
Unicode-codepoint edit coordinates are checked for integrity.

The follow-up permits only unambiguous missing positions and sparse parts,
preserving provider bytes and metadata. Item-added order and known item IDs
bind positions; explicitly supplied invalid positions are never replaced.
Item-done text must exactly match accumulated sparse deltas and terminal
ordering/snapshots must agree. Explicit part boundaries retain their closure
requirements. Client profiles requiring supplied positions remain strict;
Codex tool and hosted lifecycles keep their existing separate validators.
Omitted part positions additionally require a unique open part or the
unambiguous first-delta/next-part-added position; multiple open candidates fail.

Six API positive cases fail against the deployed validators loaded in an
isolated Python process and pass with the follow-up, without modifying source
for the red check. Tests also cover contradictory/missing identities, positions,
text and closures; mixed explicit/implicit boundaries; both output-limited
terminal spellings; inert metadata integrity; and authority denials. Real
PostgreSQL tests exercise complete and sparse streams through both configured
adapters with mocked provider HTTP, once-only accounting and no replay grants.
The follow-up PR records final test counts and the remaining live-validation
boundary. It requires separate deployment authorization and a controlled
end-to-end retest; no new gateway inference probe or capture was armed during
this follow-up investigation.
