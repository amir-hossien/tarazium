package io.github.amirhossien.tarazium.gateway;

import java.net.URI;

import org.springframework.beans.factory.annotation.Value;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.cloud.gateway.route.RouteLocator;
import org.springframework.cloud.gateway.route.builder.RouteLocatorBuilder;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.PropertySource;

import static org.springframework.http.HttpMethod.GET;

@SpringBootApplication
@PropertySource("classpath:api-gateway.properties")
public class ApiGatewayApplication {

    public static void main(String[] args) {
        SpringApplication.run(ApiGatewayApplication.class, args);
    }

    @Bean
    RouteLocator businessRoutes(RouteLocatorBuilder builder, @Value("${tarazium.business.url}") URI businessUrl) {
        return builder.routes()
            .route("business-status", route -> route.path("/api/v1/status").and().method(GET)
                .filters(filters -> filters.setPath("/internal/v1/status").filter(new UpstreamFailureFilter()))
                .uri(businessUrl))
            .build();
    }
}
