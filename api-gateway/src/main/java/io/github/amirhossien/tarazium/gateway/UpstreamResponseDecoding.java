package io.github.amirhossien.tarazium.gateway;

import io.netty.channel.ChannelHandlerContext;
import io.netty.channel.ChannelInboundHandlerAdapter;
import io.netty.handler.codec.DecoderException;
import io.netty.handler.codec.DecoderResult;
import io.netty.handler.codec.http.HttpResponse;
import org.springframework.cloud.gateway.config.HttpClientCustomizer;
import org.springframework.stereotype.Component;
import reactor.netty.http.client.HttpClient;

@Component
final class UpstreamResponseDecoding implements HttpClientCustomizer {

    @Override
    public HttpClient customize(HttpClient client) {
        return client.doOnConnected(connection -> connection.addHandlerLast(
            "tarazium-upstream-response-decoding", new ChannelInboundHandlerAdapter() {
                @Override
                public void channelRead(ChannelHandlerContext context, Object message) {
                    if (message instanceof HttpResponse response && response.decoderResult().isFailure()) {
                        // Reactor Netty propagates the decoder result's cause as-is.
                        response.setDecoderResult(DecoderResult.failure(
                            new DecoderException(response.decoderResult().cause())));
                    }
                    context.fireChannelRead(message);
                }
            }));
    }
}
