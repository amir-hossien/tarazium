package io.github.amirhossien.tarazium.gateway;

import java.net.ConnectException;
import java.net.NoRouteToHostException;
import java.net.UnknownHostException;

import io.netty.handler.codec.DecoderException;
import org.springframework.cloud.gateway.filter.GatewayFilter;
import org.springframework.cloud.gateway.filter.GatewayFilterChain;
import org.springframework.http.HttpStatus;
import org.springframework.web.server.ResponseStatusException;
import org.springframework.web.server.ServerWebExchange;
import reactor.core.publisher.Mono;
import reactor.netty.http.client.PrematureCloseException;

final class UpstreamFailureFilter implements GatewayFilter {

    @Override
    public Mono<Void> filter(ServerWebExchange exchange, GatewayFilterChain chain) {
        return chain.filter(exchange)
            .onErrorMap(this::isUnreachable, error -> new ResponseStatusException(
                HttpStatus.SERVICE_UNAVAILABLE, "Upstream service unavailable", error))
            .onErrorMap(this::isInvalidResponse, error -> new ResponseStatusException(
                HttpStatus.BAD_GATEWAY, "Invalid upstream response", error));
    }

    private boolean isUnreachable(Throwable error) {
        return error instanceof ConnectException
            || error instanceof NoRouteToHostException
            || error instanceof UnknownHostException;
    }

    private boolean isInvalidResponse(Throwable error) {
        return error instanceof DecoderException || error instanceof PrematureCloseException;
    }
}
