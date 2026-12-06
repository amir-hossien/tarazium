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

The stack publishes PostgreSQL, MongoDB, Redis, RabbitMQ AMQP, and the RabbitMQ management UI on loopback. Change their host ports with `POSTGRES_PORT`, `MONGO_PORT`, `REDIS_PORT`, `RABBITMQ_PORT`, and `RABBITMQ_MANAGEMENT_PORT`. Named volumes preserve local data across restarts.

See [ADR 0001](docs/architecture/decisions/0001-initial-service-boundaries.md) for the initial architecture.
