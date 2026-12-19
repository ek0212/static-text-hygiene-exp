---
name: static-text-hygiene
description: Clean and cut text that is not code syntax. Use when there is a lot of markdown, comments, and non-code in the repository.
---

# Overview

Clean non-code text while preserving constraints that change implementation decisions. Prefer executable code, schemas, configuration, tests, and canonical contracts over prose summaries.

Apply four rules:

1. Keep durable, decision-changing constraints directly available.
2. Retrieve task-specific detail only when the task needs it and retrieval is reliable.
3. Prefer direct code and canonical artifacts over summaries.
4. Remove non-code text that is stale, duplicated, obvious, temporary, or easy to reconstruct.

Use the two-hour durability test: if a statement could become wrong within two hours, do not commit it as static repository text unless it is operationally necessary and no code, configuration, telemetry, issue, pull request, deployment system, or existing artifact records it.

# Prerequisites

- A target file, folder, diff, or repository. If none is supplied, use the current diff.
- Version control or a recoverable snapshot of the original text.
- The authoritative code, schema, configuration, test, provider contract, policy, or decision record.
- A baseline count of tracked non-code text lines before editing.
- A maximum cut cap `X%` substituted by the caller before running (for example, `50%` for a conservative pass, `80%` for ~5x compression, or `90%` for ~10x compression).
- Explicit exclusions for generated, vendored, dependency, build-output, and version-control directories.
- A complete inventory when the user requests repository-wide cleanup. Do not infer repository-wide cleanliness from a sample.

Treat code syntax as the primary source of truth. Comments and docstrings embedded in code are in scope, but executable statements are not.

# Execution Steps

1. **Inventory the text.** Find maintained Markdown, comments, docstrings, TODOs, agent instructions, repository guides, checklists, status notes, and decision records. Record exclusions.

2. **Find the source of truth.** Prefer current code, schemas, configuration, tests, generated artifacts, provider contracts, and active decisions. Preserve original text through version control or an external audit record before editing an unversioned artifact.

3. **Classify each item.** Keep contracts, security or compliance constraints, traps, required ordering, non-obvious rationale, and maintained decision history. Mark everything else for removal, correction, narrowing, relocation, or replacement with a short canonical link.

4. **Apply the two-hour test.** Remove near-term status, current measurements, temporary investigation notes, and expected-soon decisions from committed static text. Put them in telemetry, issues, pull requests, deployment status, incident tools, or session artifacts.

5. **Clean and cut.** Prefer deletion when code or a canonical artifact already provides the fact. Remove duplicated summaries, obvious comments, generic advice, repository tours, completed checklists, commented-out code, obsolete TODOs, and repeated status notes. Make the smallest edits that resolve every justified item.

6. **Enforce the cap.** Never remove more than X% of the repository's tracked non-code text lines in one cleanup. Stop at the cap and report remaining candidates for a later pass.

7. **Search references.** Search changed symbols, concepts, paths, decisions, and instruction phrases. Check semantic renames, not only exact names. Resolve conflicts at the authoritative source instead of adding another explanation.

8. **Validate.** Confirm preserved constraints match their source, links resolve, decision history remains recoverable, and no new duplicate or conflict was introduced. Run the smallest available documentation, YAML, link, or repository checks.

9. **Report.** State files changed, text removed or retained, canonical sources used, exclusions, before-and-after non-code line counts, percentage cut, validation, and remaining candidates. Keep detailed cleanup reports outside the target repository unless the user requests a maintained artifact.

# Examples

## 1. Durable constraints to keep directly available

- `Never edit generated/clients; regenerate it from schemas/client-api.yaml.`
- `Persist timestamps in UTC.`
- `Customer data must stay within the configured sovereign region.`
- `Run npm test and npm run typecheck before completing changes.`
- `This package supports Node.js 22 and later.`
- `Never log authentication tokens or raw customer prompts.`
- `Database migrations must remain backward compatible during rolling deployment.`

## 2. Task-specific details to retrieve when needed

- Load the Payments deployment procedure only for a Payments release.
- Load the database rollback guide when modifying a migration.
- Read the authentication provider contract when changing token handling.
- Retrieve relevant ADRs when modifying an architectural boundary.
- Load the accessibility checklist when building an interactive component.
- Retrieve the incident runbook when diagnosing a production alert.
- Load mobile-specific guidance only when changing the mobile application.

Keep an immediate safety, compliance, or data-loss constraint directly available when retrieval could miss it. Retrieve the supporting detail.

## 3. Direct code and canonical artifacts to prefer over summaries

- Read the function signature instead of keeping a comment that lists its parameters.
- Read `package.json` instead of maintaining a Markdown dependency list.
- Read the schema instead of maintaining a prose list of database fields.
- Read CI configuration instead of duplicating build commands across guides.
- Read tests instead of summarizing supported edge cases in comments.
- Read feature-flag configuration instead of documenting which flags are currently enabled.
- Read generated telemetry instead of committing current row counts or latency measurements.
- Read the provider contract instead of copying its limits into several files.
- Keep an ADR as the canonical decision record instead of summarizing it differently across guides.

A short pointer may identify a difficult-to-discover canonical source. The pointer should not restate it.

## 4. Non-code text to clean and cut

Remove or reduce:

- comments that repeat the next statement;
- repository tours that tools can reconstruct;
- generic advice such as `write clean code`;
- completed checklists;
- commented-out code;
- ownerless, completed, or obsolete TODOs;
- temporary investigation hypotheses;
- pull-request-specific implementation narratives;
- duplicate or conflicting instructions;
- repeated implementation-status notes;
- metrics copied from telemetry;
- Markdown whose guidance already exists in code or configuration;
- comments describing obvious control flow;
- explanations of decisions already recorded in an ADR.

Preserve:

- security and compliance constraints;
- non-obvious failure traps;
- external compatibility requirements;
- reasons behind counterintuitive implementation choices;
- public API contracts;
- required ordering that code cannot clearly enforce;
- ADR history;
- workarounds whose removal would reintroduce a known defect.

## Two-hour durability examples

Do not commit:

- `The deployment is currently blocked.`
- `This endpoint is failing today.`
- `The table contains 5.8 million rows.`
- `Use the old API until the new deployment finishes.`
- `PR 123 should merge shortly.`
- `This feature is temporarily disabled.`
- `The current latency is 429 ms.`

If temporary text is unavoidable, state its authoritative source, scope, owner, and removal condition.

# Limitations

- Never cut more than X% of the repo. For this skill, measure the cap against tracked non-code text lines because code syntax is outside scope.
- Do not modify executable code while cleaning text. Comments and docstrings may change when they are stale, misleading, or redundant.
- Do not remove contracts, safety constraints, compliance requirements, non-obvious rationale, or decision history merely to reduce text.
- Do not replace canonical evidence with a summary or index-only description.
- Do not perform general copyediting, tone rewrites, or cosmetic documentation expansion.
- Do not commit temporary text when a live system or existing artifact can represent it.
- If authority is unclear, preserve the text and report the uncertainty rather than guessing.
- If the requested cleanup exceeds the X% cap, stop and identify the remaining candidates instead of continuing.
