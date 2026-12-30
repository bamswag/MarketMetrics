# MarketMetrics six-chat workflow

Start at [AGENTS.md](../AGENTS.md). Use the [roadmap](roadmap.md) for status, [decisions](decisions.md) for approved choices and [verification](verification.md) for evidence. The [project log](../PROJECTLOG.md) is historical. Use the existing MarketMetrics chats and match the project path as well as the title.

## Responsibilities and lifecycle

1. **Plan — Roadmap Organisation.** Check repository and publication evidence. Sequence work and write a concise brief with ID, outcome, current behaviour, scope, exclusions, dependencies, decisions, design references, risks, acceptance criteria and checks. Link it from the roadmap. Keep proposals separate from approved work.
2. **Approve — owner.** Record explicit implementation approval and its boundaries. A plan, design or handoff grants no permission to implement. Default to one active feature. Parallel work requires separate approvals, independent scope and agreed shared-file ownership.
3. **Implement — Feature Implementation.** One delivery lead owns the outcome across UI, backend, API and data. Read the brief, decisions, code and tests. Notify Testing at start. Run development checks, document changed contracts and request independent review. Pause affected work for conflicting requirements, expanded scope or unapproved security or architecture decisions. Perform Git operations only when authorised.
4. **Verify — Testing.** Match the exact candidate to the criteria. Arrange genuinely independent security, database, API, browser or CI reviews where relevant. Record passed, failed, blocked and unverified checks. Reuse matching revision, scope and environment evidence without waiving required independent reviews. Recheck affected evidence after changes.
5. **Accept — Roadmap Organisation.** Reconcile results, flag missing evidence and recommend readiness. Record acceptance only after required verification and explicit owner acceptance of that candidate. Testing, commits, pushes and deployment carry no acceptance authority.
6. **Publish or deploy — GitHub.** Verify repository, branch, SHA, pull request, merge and CI state. Perform only authorised operations and report each outcome separately. Check the [deployment guide](../DEPLOYMENT.md) and [production workflow](../.github/workflows/deploy-production.yml) first. Pushes to main, including merges and documentation changes, trigger validation only. Manual dispatch on main can deploy and migrate production after validation passes. Confirm authority for those effects first. Track local commit, push, PR, merge, CI and deployment separately.

**Documentation** maintains technical references, approved decisions and outstanding findings. Assess affected documents after changes and publication, preserve unrelated edits and report updates and unresolved questions. Send evidence to Roadmap Organisation for status changes.

**Context Management** prepares a starting pack for approved work or a new chat, an evidence map for review, and a continuity handoff for long conversations, restarts or transfers. Include the requested action, scope and exclusions, requirements, decisions, source files, contracts, baseline or candidate, evidence and open questions. Label facts, assumptions and unverified claims. Send only changes that affect the recipient's next action and link prior evidence. This role has no approval, verification or status ownership.

## Targeted handoffs

| Sender → recipient | When and what to send |
| --- | --- |
| Feature Implementation → Testing | At start send ID, approved scope, criteria, designs, expected behaviour and boundaries. Ask for a verification plan. At review send exact candidate, changed behaviour and contracts, checks, results, risks and gaps. Ask Testing to select checks and specialist reviews. |
| Delivery and verification chats → Roadmap Organisation | Report start, scope or requirement changes, review readiness, testing completion, blockers and resolutions, pushes, and acceptance requests or decisions. Roadmap Organisation checks the evidence and updates the register. |
| GitHub or authorised operator → Documentation | After each commit or push send ID, description, exact SHA, branch, local or pushed state, repository link, tests, CI and documentation action. Send publication updates to Roadmap Organisation too. |
| Any chat → affected role | Send the relevant decision, contract or evidence with a specific request. Involve Testing for verification and Documentation for records. |

Use this compact format and omit irrelevant fields.

> ID and requested action · lead · approved scope and exclusions · implementation state · SHA or base plus diff link · checks, independent results and gaps · Git and deployment state · owner acceptance · blocker and next owner · brief, decision and evidence links.

## Delivery and recovery

At each milestone the sender identifies the project chat and invokes direct messaging when available. Request a short acknowledgement. Record send status separately from a recipient reply. A shared file or successful send alone does not establish review. If delivery fails or is uncertain, give the owner a ready-to-forward message naming the destination and report the missing receipt to Roadmap Organisation. Reconcile pending receipts at the next relevant turn.

The available Codex tools support agent-invoked messages and scheduled tasks. No verified Git-event trigger routes messages into these chats. For commits or pushes outside Codex, the person performing the operation reports SHA, branch, operation and repository link to GitHub. GitHub checks the evidence and routes the publication handoffs. At the next relevant turn compare local and remote history and CI against the roadmap to catch missed events.
