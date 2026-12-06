package io.github.amirhossien.tarazium.business;

import org.junit.jupiter.api.Test;
import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.server.LocalServerPort;
import org.springframework.test.web.reactive.server.WebTestClient;

@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT)
class BusinessServiceIT {

    @LocalServerPort
    int port;

    @Test
    void given_running_business_service_when_health_is_requested_then_health_is_up() {
        WebTestClient.bindToServer().baseUrl("http://127.0.0.1:" + port).build()
            .get().uri("/actuator/health").exchange()
            .expectStatus().isOk()
            .expectBody().jsonPath("$.status").isEqualTo("UP");
    }
}
