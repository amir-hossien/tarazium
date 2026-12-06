# tarazium
An open-source, cloud-native financial and business management platform for invoicing, accounting, installment management, inventory, and payments

## Backend development

Use Temurin Java 25, Docker, and Docker Compose. The Maven Wrapper pins Maven 3.9.12 and verifies the downloaded distribution.

```sh
./mvnw verify
```

This runs unit tests, starts both Spring Boot applications on ephemeral loopback ports for the Gateway forwarding test, and runs a PostgreSQL 17.6 JDBC smoke test through Testcontainers. Keep Ryuk enabled. On managed rootless Docker, set `TESTCONTAINERS_DOCKER_SOCKET_OVERRIDE` to the daemon-visible socket path when it differs from the Java client's socket path.

Run the independently packaged applications in separate terminals after building.

```sh
java -jar business-service/target/business-service-0.1.0-exec.jar
java -jar api-gateway/target/api-gateway-0.1.0-exec.jar
```

```sh
curl -fsS http://127.0.0.1:8080/api/v1/status
curl -fsS http://127.0.0.1:8080/actuator/health
curl -fsS http://127.0.0.1:8081/actuator/health
```

Both apps bind to loopback by default. Override `SERVER_ADDRESS` and `SERVER_PORT` per process for deployment. Set `TARAZIUM_BUSINESS_URL` on the Gateway when the business service is at a different address.

## Local infrastructure

Set `POSTGRES_PASSWORD`, `MONGO_ROOT_PASSWORD`, `REDIS_PASSWORD`, and `RABBITMQ_PASSWORD` in your shell or an ignored `.env` file before starting Compose. Use independent local credentials. The example status route and the test suite work independently of this stack.

```sh
docker compose config --quiet
docker compose up -d --wait
docker compose down
```

The stack publishes PostgreSQL, MongoDB, Redis, RabbitMQ AMQP, and the RabbitMQ management UI on loopback. Change their host ports with `POSTGRES_PORT`, `MONGO_PORT`, `REDIS_PORT`, `RABBITMQ_PORT`, and `RABBITMQ_MANAGEMENT_PORT`. Named volumes preserve local data across restarts. PostgreSQL health uses its TCP listener on port 5432.

Use `docker compose config --quiet` to validate configuration. The regular render expands password variables into the output. Redact environment values and credentials embedded in command arguments or labels before sharing rendered configuration or `docker inspect` output.

The development stack retains Redis 7.4.5, which is affected by [CVE-2025-49844](https://github.com/redis/redis/security/advisories/GHSA-4789-qfc9-5f9q). Update and validate the image before sharing the stack or deploying it. Redis identifies 7.4.6 as the first patched release on the 7.4 line.

See [ADR 0001](docs/architecture/decisions/0001-initial-service-boundaries.md) for the initial architecture.

## Runtime baseline

The parent POM aligns Spring Boot 4.0.10 with Spring Cloud 2025.1.5. The BOMs resolve Gateway 5.0.5 and Netty 4.2.20.Final. Keep the Boot and Cloud versions compatible when updating the baseline.

## Gateway response behavior

The Gateway forwards valid upstream responses, including upstream HTTP errors, with normal HTTP proxy header handling. Gateway-generated failures use the following status codes.

| Condition | Status |
| --- | --- |
| The upstream connection cannot be established | `503 Service Unavailable` |
| The upstream response is malformed or the upstream closes before sending a response | `502 Bad Gateway` |
| The upstream does not send response headers within five seconds | `504 Gateway Timeout` |
| An unexpected Gateway error occurs | `500 Internal Server Error` |
| No route matches the path and method | `404 Not Found` |

These mappings apply before the response is committed. A failure during an already-started response can interrupt the stream. Clients should use the HTTP status for Gateway-generated errors. RFC 9457 Problem Details is a candidate when consumers need a stable machine-readable error contract. The foundation uses Spring Boot's sanitized error response and preserves upstream response bodies.

## Dependency and secret checks

Dependabot proposes weekly updates for Maven, GitHub Actions, and the root Compose file. Review Boot and Cloud updates together. Java source image literals, including the PostgreSQL Testcontainers version, need separate review. Add the Docker ecosystem when the repository has Dockerfiles or other supported Docker manifests.

A minimal CI rollout starts with a pinned [Gitleaks CLI](https://github.com/gitleaks/gitleaks) scan for PR changes and a [Trivy](https://github.com/aquasecurity/trivy) scan of built images by digest and packaged Java artifacts. Seed the vulnerability databases on a runner with approved registry access and cache them with a freshness limit. Treat a scanner or database failure as an incomplete check. Review results for affected version, reachability, and fix availability before blocking on a match. Keep any exception narrow, documented, assigned, and time limited.

Gitleaks CLI is MIT-licensed. Verify separate terms before adopting its GitHub Action. Trivy and [OWASP Dependency-Check](https://github.com/dependency-check/DependencyCheck) use Apache-2.0. Dependency-Check is an alternative Maven-focused cross-check. Its NVD synchronization adds network and cache maintenance, and CPE matches can need manual confirmation. Start with one vulnerability scanner and review false positives before adding a second. Avoid uploading scan logs or artifacts containing credentials.
