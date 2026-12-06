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
