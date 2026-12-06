# Tarazium engineering conventions

## Architecture

- Keep services independently deployable. The Gateway owns edge routing. Each business service owns its domain behavior, data, and schema migrations.
- Use REST for synchronous service APIs and RabbitMQ for asynchronous domain integration events. Treat APIs and event schemas as versioned contracts.
- Use ports and adapters when domain behavior or infrastructure boundaries justify them. Keep domain logic independent of transports and persistence.
- Access service-owned data through the owning API or event contract. Keep persistence entities local to their owning service.
- Use a transactional outbox when a committed business operation publishes an event. Make financial event consumers idempotent and persist deduplication with the business outcome.

## Build and tests

- Use Java 25 and the committed Maven Wrapper. Manage Spring, Testcontainers, and JUnit versions through the parent BOMs where available.
- Place fast tests in `*Test` classes and integration tests in `*IT` classes. Name test methods `given_when_then` with the setup, action, and expected outcome.
- Run `./mvnw verify` before opening or updating a pull request. Use real HTTP and Testcontainers at service boundaries and run those checks in CI.
- Update the architecture decisions when a change alters service boundaries or integration choices.

## Security and operations

- Read deployment configuration from environment variables and source credentials from the environment or a secret manager. Keep local credentials in ignored files.
- Keep local listeners on loopback by default. Expose only health through Actuator with details hidden.
- Keep dependencies and container images versioned. Review patch updates and deployment exposure before releasing.
- Give services separate datastore credentials and permissions. Avoid logging credentials, tokens, or financial data.

## Git

- Start feature branches from current `origin/main`. Commit to the feature branch and open a pull request targeting `main` after verification.
- Keep `main` protected and leave other branches and pull requests untouched unless the task explicitly includes them.

## Pull request lifecycle

1. Confirm the task scope, repository state, CI configuration, and applicable branch rules. Branch from the latest `origin/main`, or document a dependency on an existing branch. Use `feat/<topic>`, `fix/<topic>`, `chore/<topic>`, or `docs/<topic>`. Use Conventional Commits such as `fix(gateway): handle upstream timeouts`.
2. Make changes with regression coverage where behavior changes. Run the Maven Wrapper with Java 25 and use Docker for integration tests. For infrastructure changes, additionally validate Compose and test the affected services. Update user-facing documentation and architecture decisions when behavior or service boundaries change.
3. Review the diff for correctness, compatibility, security, and secret exposure. Pin external Actions to full upstream commit SHAs, grant workflow permissions per job, and keep untrusted PR verification on `pull_request` without repository secrets. Keep `verify` available for every PR targeting a protected branch.
4. Commit and push the verified branch. Open a PR with a Conventional Commit title, a summary, verification evidence, and any migration or rollback notes. Request any review required by branch rules. Require maintainer review before merging changes to workflows, credentials or access controls, or financial behavior.
5. Monitor checks on the latest head SHA. Read the failed step and reproduce locally when practical. Retry a likely transient failure once. Fix deterministic failures on the branch, rerun verification, and report a persistent blocker with the failing command and relevant redacted logs. Treat cancelled, missing, and stale checks as unresolved.
6. Enable squash auto-merge only with task authorization for merge, on a trusted same-repository branch targeting `main`. Confirm the PR is ready, its current head is reviewed as applicable, required checks and rules apply, and there are no unresolved findings or review requests. Never enable auto-merge for external contributions or bypass protections. For drafts, wait for the responsible maintainer to mark them ready.
7. Verify GitHub records the squash merge, check the resulting commit and post-merge run on `main`, and confirm automatic branch deletion. Delete a remaining branch only when authorized and after verifying it contains no unmerged work.

A PR is ready when the intended behavior is verified, applicable CI is successful for the current revision, findings and required reviews are resolved, and documentation reflects the change. For tasks authorized through merge, completion also requires checking the merge and branch cleanup.

GitHub Actions verifies pushes and PRs. A connected Codex session can develop, publish, and monitor changes when its credentials permit. Unattended task intake and remediation require an explicitly configured integration with scoped credentials and a trusted trigger. Check merge and rerun permissions in the active environment before relying on them.
