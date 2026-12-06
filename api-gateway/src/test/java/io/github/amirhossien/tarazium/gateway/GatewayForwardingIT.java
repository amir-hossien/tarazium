package io.github.amirhossien.tarazium.gateway;

import io.github.amirhossien.tarazium.business.BusinessServiceApplication;
import org.junit.jupiter.api.Test;
import org.springframework.boot.builder.SpringApplicationBuilder;
import org.springframework.boot.web.server.context.WebServerApplicationContext;
import org.springframework.test.web.reactive.server.WebTestClient;

class GatewayForwardingIT {

    @Test
    void given_running_services_when_public_route_is_requested_then_gateway_returns_business_response() {
        try (var business = new SpringApplicationBuilder(BusinessServiceApplication.class)
                 .run("--server.port=0", "--spring.cloud.gateway.server.webflux.enabled=false");
             var gateway = new SpringApplicationBuilder(ApiGatewayApplication.class)
                 .run("--server.port=0", "--tarazium.business.url=http://127.0.0.1:" + portOf(business))) {
            var client = WebTestClient.bindToServer().baseUrl("http://127.0.0.1:" + portOf(gateway)).build();

            client.get().uri("/api/v1/status").exchange()
                .expectStatus().isOk()
                .expectBody()
                .jsonPath("$.service").isEqualTo("business-service")
                .jsonPath("$.status").isEqualTo("available");
            client.post().uri("/api/v1/status").exchange().expectStatus().isNotFound();
            client.get().uri("/internal/v1/status").exchange().expectStatus().isNotFound();
            client.get().uri("/actuator/health").exchange()
                .expectStatus().isOk()
                .expectBody().jsonPath("$.status").isEqualTo("UP");
        }
    }

    private static int portOf(org.springframework.context.ConfigurableApplicationContext context) {
        return ((WebServerApplicationContext) context).getWebServer().getPort();
    }
}
