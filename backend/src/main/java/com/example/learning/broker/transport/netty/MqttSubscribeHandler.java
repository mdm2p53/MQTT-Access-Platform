package com.example.learning.broker.transport.netty;

import com.example.learning.broker.application.MqttSubscriptionService;
import io.netty.channel.ChannelHandler;
import io.netty.channel.ChannelHandlerContext;
import io.netty.channel.SimpleChannelInboundHandler;
import io.netty.handler.codec.mqtt.MqttMessageBuilders;
import io.netty.handler.codec.mqtt.MqttQoS;
import io.netty.handler.codec.mqtt.MqttSubAckMessage;
import io.netty.handler.codec.mqtt.MqttSubscribeMessage;
import io.netty.handler.codec.mqtt.MqttTopicSubscription;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.stereotype.Component;

import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.Executor;
import java.util.concurrent.RejectedExecutionException;

@Component
@ChannelHandler.Sharable
public class MqttSubscribeHandler
        extends SimpleChannelInboundHandler<MqttSubscribeMessage> {

    private final MqttSubscriptionService subscriptionService;

    private final Executor databaseExecutor;

    public MqttSubscribeHandler(
            MqttSubscriptionService subscriptionService,

            @Qualifier("mqttAuthenticationExecutor")
            Executor databaseExecutor
    ) {
        this.subscriptionService = subscriptionService;
        this.databaseExecutor = databaseExecutor;
    }

    @Override
    protected void channelRead0(
            ChannelHandlerContext context,
            MqttSubscribeMessage subscribeMessage
    ) {
        Boolean authenticated = context.channel()
                .attr(MqttChannelAttributes.AUTHENTICATED)
                .get();

        if (!Boolean.TRUE.equals(authenticated)) {
            System.out.println(
                    "未认证连接发送SUBSCRIBE,连接将被关闭"
            );
            context.close();
            return;
        }

        String clientId = context.channel()
                .attr(MqttChannelAttributes.CLIENT_ID)
                .get();

        if (clientId == null) {
            System.out.println("收到subscribe,但是当前链接没有clientId");
            context.close();
            return;
        }

        int packetId =
                subscribeMessage.variableHeader().messageId();

        List<String> topicFilters = new ArrayList<>();

        for (MqttTopicSubscription topicSubscription
                : subscribeMessage
                        .payload()
                        .topicSubscriptions()) {

            topicFilters.add(
                    topicSubscription.topicFilter()
            );
        }

        if (topicFilters.isEmpty()) {
            System.out.println(
                    "SUBSCRIBE没有包含Topic Filter,连接将被关闭"
            );
            context.close();
            return;
        }

        try {
            List<String> copiedTopicFilters =
                    List.copyOf(topicFilters);

            databaseExecutor.execute(
                    () -> saveSubscriptionsInBackground(
                            context,
                            clientId,
                            packetId,
                            copiedTopicFilters
                    )
            );
        } catch (RejectedExecutionException exception) {
            System.out.println(
                    "订阅数据库线程池繁忙,clientId:"
                            + clientId
            );

            sendSubAck(
                    context,
                    clientId,
                    packetId,
                    createFailureResults(topicFilters.size())
            );
        }
    }

    private void saveSubscriptionsInBackground(
            ChannelHandlerContext context,
            String clientId,
            int packetId,
            List<String> topicFilters
    ) {
        List<MqttQoS> resultCodes = new ArrayList<>();

        for (String topicFilter : topicFilters) {
            try {
                /*
                 * 当前Broker只支持QoS 0，
                 * 所以保存和授予的QoS都是0。
                 */
                subscriptionService.saveSubscription(
                        clientId,
                        topicFilter,
                        0
                );

                resultCodes.add(
                        MqttQoS.AT_MOST_ONCE
                );

                System.out.println(
                        "MQTT订阅已保存到MySQL和内存,"
                                + "clientId:"
                                + clientId
                                + ",topicFilter:"
                                + topicFilter
                );
            } catch (RuntimeException exception) {
                /*
                 * 一个Topic保存失败，不影响SUBACK中报告
                 * 其他Topic各自的处理结果。
                 */
                resultCodes.add(MqttQoS.FAILURE);

                System.out.println(
                        "MQTT订阅保存失败,"
                                + "clientId:"
                                + clientId
                                + ",topicFilter:"
                                + topicFilter
                                + ",reason:"
                                + exception.getMessage()
                );
            }
        }

        /*
         * 数据库任务完成后，不能在后台线程直接更新网络状态。
         *
         * eventLoop().execute()把发送SUBACK的操作
         * 重新交回当前Channel所属的Netty EventLoop。
         */
        List<MqttQoS> copiedResultCodes =
                List.copyOf(resultCodes);

        context.channel().eventLoop().execute(
                () -> sendSubAck(
                        context,
                        clientId,
                        packetId,
                        copiedResultCodes
                )
        );
    }

    private void sendSubAck(
            ChannelHandlerContext context,
            String clientId,
            int packetId,
            List<MqttQoS> resultCodes
    ) {
        /*
         * 数据库处理期间，客户端可能已经断开。
         * 已断开的Channel不再发送SUBACK。
         */
        if (!context.channel().isActive()) {
            return;
        }

        MqttMessageBuilders.SubAckBuilder subAckBuilder =
                MqttMessageBuilders.subAck()
                        .packetId(packetId);

        for (MqttQoS resultCode : resultCodes) {
            subAckBuilder.addGrantedQos(resultCode);
        }

        MqttSubAckMessage subAckMessage =
                subAckBuilder.build();

        context.writeAndFlush(subAckMessage);

        System.out.println(
                "已向客户端发送SUBACK,clientId:"
                        + clientId
                        + ",packetId:"
                        + packetId
        );
    }

    private List<MqttQoS> createFailureResults(int count) {
        List<MqttQoS> failureResults =
                new ArrayList<>();

        for (int index = 0; index < count; index++) {
            failureResults.add(MqttQoS.FAILURE);
        }

        return List.copyOf(failureResults);
    }
}
