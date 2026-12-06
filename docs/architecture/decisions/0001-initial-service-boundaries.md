# ADR 0001 — Initial service boundaries

**Status** Accepted

## Context

Tarazium will cover invoicing, accounting, installments, inventory, and payments. The first release needs a build and deployment baseline and an end-to-end route while those domain boundaries are still being defined.

## Decision

Start with two independently packaged Spring Boot applications. The WebFlux Gateway owns public routing and forwards `GET /api/v1/status` to the business service. The business service contains the initial API and will own its domain behavior and storage as use cases are introduced. The Maven reactor shares build policy and versions. The Gateway depends on the business application only for its forwarding integration test.

Introduce a separate service when a bounded context has a clear data owner, an independently operated lifecycle, and a contract its consumers can rely on. Use ports and adapters when a use case needs separation from persistence, messaging, or delivery mechanisms. Keep database access and persistence models within the owning service.

Use REST for synchronous requests and RabbitMQ for versioned asynchronous integration events. When a business transaction publishes events, write the event to an outbox in the same local transaction and relay it after commit. Financial consumers must handle duplicate delivery idempotently and record the idempotency outcome atomically with the financial effect.

## Consequences

The initial deployment contains two processes and one network hop. Each application has its own health endpoint, config, and executable artifact. The example route provides a real forwarding check. Data ownership, authentication, and event publishing will be implemented with the first relevant use cases. The Compose stack provides isolated local infrastructure for development.
