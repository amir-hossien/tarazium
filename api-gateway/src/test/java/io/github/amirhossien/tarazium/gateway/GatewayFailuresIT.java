package io.github.amirhossien.tarazium.gateway;

import java.net.InetAddress;
import java.net.ServerSocket;

import org.junit.jupiter.api.Test;
import org.springframework.boot.builder.SpringApplicationBuilder;
import org.springframework.boot.web.server.context.WebServerApplicationContext;
import org.springframework.context.ConfigurableApplicationContext;
import org.springframework.http.HttpStatus;
import org.springframework.test.web.reactive.server.WebTestClient;
import reactor.core.publisher.Mono;
import reactor.netty.http.server.HttpServer;
import reactor.netty.tcp.TcpServer;

class GatewayFailuresIT {

    @Test
    void given_closed_upstream_port_when_forwarding_then_gateway_returns_503() throws Exception {
        int port;
        try (var socket = new ServerSocket(0, 1, InetAddress.getByName("127.0.0.1"))) {
            port = socket.getLocalPort();
        }

        try (var gateway = startGateway(port)) {
            request(gateway).expectStatus().isEqualTo(HttpStatus.SERVICE_UNAVAILABLE);
        }
    }

    @Test
    void given_silent_upstream_when_response_deadline_expires_then_gateway_returns_504() {
        var upstream = HttpServer.create().host("127.0.0.1")
            .handle((request, response) -> Mono.never()).bindNow();
        try (var gateway = startGateway(upstream.port(), "500ms")) {
            request(gateway).expectStatus().isEqualTo(HttpStatus.GATEWAY_TIMEOUT);
        } finally {
            upstream.disposeNow();
        }
    }

    @Test
    void given_invalid_upstream_response_when_forwarding_then_gateway_returns_502() {
        var upstream = TcpServer.create().host("127.0.0.1")
            .handle((in, out) -> in.receive().take(1).then(out.sendString(Mono.just("not HTTP\r\n\r\n")).then()))
            .bindNow();
        try (var gateway = startGateway(upstream.port())) {
            request(gateway).expectStatus().isEqualTo(HttpStatus.BAD_GATEWAY);
        } finally {
            upstream.disposeNow();
        }
    }

    @Test
    void given_upstream_http_error_when_forwarding_then_gateway_preserves_status_headers_and_body() {
        var upstream = HttpServer.create().host("127.0.0.1")
            .route(routes -> routes.get("/internal/v1/status", (request, response) -> response.status(503)
                .header("X-Upstream", "business-service")
                .sendString(Mono.just("upstream response body"))))
            .bindNow();
        try (var gateway = startGateway(upstream.port())) {
            request(gateway).expectStatus().isEqualTo(HttpStatus.SERVICE_UNAVAILABLE)
                .expectHeader().valueEquals("X-Upstream", "business-service")
                .expectBody(String.class).isEqualTo("upstream response body");
        } finally {
            upstream.disposeNow();
        }
    }

    private static ConfigurableApplicationContext startGateway(int port) {
        return startGateway(port, "5s");
    }

    private static ConfigurableApplicationContext startGateway(int port, String timeout) {
        return new SpringApplicationBuilder(ApiGatewayApplication.class)
            .run("--server.port=0", "--tarazium.business.url=http://127.0.0.1:" + port,
                "--spring.cloud.gateway.server.webflux.httpclient.response-timeout=" + timeout);
    }

    private static WebTestClient.ResponseSpec request(ConfigurableApplicationContext gateway) {
        int port = ((WebServerApplicationContext) gateway).getWebServer().getPort();
        return WebTestClient.bindToServer().baseUrl("http://127.0.0.1:" + port).build()
            .get().uri("/api/v1/status").exchange();
    }
}
