package com.example.learning.broker.transport.netty;

import com.example.learning.broker.application.MqttSubscriptionService;
import io.netty.channel.ChannelHandler;
import io.netty.channel.ChannelHandlerContext;
import io.netty.channel.SimpleChannelInboundHandler;
import io.netty.handler.codec.mqtt.MqttMessageBuilders;
import io.netty.handler.codec.mqtt.MqttUnsubAckMessage;
import io.netty.handler.codec.mqtt.MqttUnsubscribeMessage;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.stereotype.Component;

import java.util.List;
import java.util.concurrent.Executor;
import java.util.concurrent.RejectedExecutionException;

/**
 * 处理MQTT UNSUBSCRIBE报文。
 *
 * 主要职责：
 * 1. 检查客户端是否已经认证；
 * 2. 读取packetId和需要取消的Topic Filter；
 * 3. 把数据库删除工作交给后台线程；
 * 4. 删除成功后回到Netty EventLoop发送UNSUBACK。
 *
 * 本类不直接操作Repository和SubscriptionRegistry，
 * 具体删除业务交给MqttSubscriptionService。
 */
@Component
@ChannelHandler.Sharable
public class MqttUnsubscribeHandler
        extends SimpleChannelInboundHandler<MqttUnsubscribeMessage> {

    /**
     * 负责同时删除MySQL和内存订阅。
     */
    private final MqttSubscriptionService subscriptionService;

    /**
     * 负责让数据库操作离开Netty EventLoop。
     *
     * 当前暂时共用已有的认证后台线程池。
     */
    private final Executor databaseExecutor;

    /**
     * Spring创建本Handler时注入两个依赖。
     */
    public MqttUnsubscribeHandler(
            MqttSubscriptionService subscriptionService,

            @Qualifier("mqttAuthenticationExecutor")
            Executor databaseExecutor
    ) {
        this.subscriptionService = subscriptionService;
        this.databaseExecutor = databaseExecutor;
    }

    /**
     * Netty收到UNSUBSCRIBE报文时调用。
     *
     * 本方法运行在Netty EventLoop中，
     * 所以只提取普通Java数据，不执行MySQL删除。
     */
    @Override
    protected void channelRead0(
            ChannelHandlerContext context,
            MqttUnsubscribeMessage unsubscribeMessage
    ) {
        Boolean authenticated = context.channel()
                .attr(MqttChannelAttributes.AUTHENTICATED)
                .get();

        if (!Boolean.TRUE.equals(authenticated)) {
            System.out.println(
                    "未认证连接发送UNSUBSCRIBE,连接将被关闭"
            );
            context.close();
            return;
        }

        String clientId = context.channel()
                .attr(MqttChannelAttributes.CLIENT_ID)
                .get();

        if (clientId == null) {
            System.out.println(
                    "收到UNSUBSCRIBE,但是当前连接没有clientId"
            );
            context.close();
            return;
        }

        /*
         * UNSUBACK必须使用和UNSUBSCRIBE相同的packetId。
         */
        int packetId =
                unsubscribeMessage.variableHeader().messageId();

        /*
         * channelRead0结束后，Netty可能释放unsubscribeMessage。
         *
         * 因此这里把Topic列表复制成普通、不可修改的Java List，
         * 后台线程不再访问Netty报文对象。
         */
        List<String> topicFilters =
                List.copyOf(
                        unsubscribeMessage
                                .payload()
                                .topics()
                );

        /*
         * MQTT UNSUBSCRIBE必须至少包含一个Topic Filter。
         */
        if (topicFilters.isEmpty()) {
            System.out.println(
                    "UNSUBSCRIBE没有包含Topic Filter,连接将被关闭"
            );
            context.close();
            return;
        }

        try {
            databaseExecutor.execute(
                    () -> removeSubscriptionsInBackground(
                            context,
                            clientId,
                            packetId,
                            topicFilters
                    )
            );
        } catch (RejectedExecutionException exception) {
            /*
             * MQTT 3.1.1的UNSUBACK没有失败原因码。
             *
             * 线程池无法接收任务时，
             * 不能返回虚假的成功UNSUBACK，也不能阻塞EventLoop，
             * 所以关闭连接，让客户端之后重新连接并重试。
             */
            System.out.println(
                    "取消订阅数据库线程池繁忙,clientId:"
                            + clientId
            );
            context.close();
        }
    }

    /**
     * 在后台线程中删除全部Topic订阅。
     */
    private void removeSubscriptionsInBackground(
            ChannelHandlerContext context,
            String clientId,
            int packetId,
            List<String> topicFilters
    ) {
        try {
            for (String topicFilter : topicFilters) {
                boolean removed =
                        subscriptionService.removeSubscription(
                                clientId,
                                topicFilter
                        );

                if (removed) {
                    System.out.println(
                            "MQTT订阅已从MySQL和内存删除,"
                                    + "clientId:"
                                    + clientId
                                    + ",topicFilter:"
                                    + topicFilter
                    );
                } else {
                    /*
                     * 删除不存在的订阅不属于协议错误。
                     * 客户端仍然会收到正常UNSUBACK。
                     */
                    System.out.println(
                            "客户端取消了不存在的订阅,"
                                    + "clientId:"
                                    + clientId
                                    + ",topicFilter:"
                                    + topicFilter
                    );
                }
            }
        } catch (RuntimeException exception) {
            /*
             * 如果MySQL发生异常，
             * MQTT 3.1.1无法通过UNSUBACK返回失败原因。
             *
             * 回到EventLoop关闭连接，不发送虚假的成功响应。
             */
            System.out.println(
                    "MQTT取消订阅失败,clientId:"
                            + clientId
                            + ",reason:"
                            + exception.getMessage()
            );

            context.channel().eventLoop().execute(
                    () -> {
                        if (context.channel().isActive()) {
                            context.close();
                        }
                    }
            );
            return;
        }

        /*
         * 数据库删除完成后，
         * 回到当前Channel所属的EventLoop发送UNSUBACK。
         */
        context.channel().eventLoop().execute(
                () -> sendUnsubAck(
                        context,
                        clientId,
                        packetId
                )
        );
    }

    /**
     * 在Netty EventLoop中发送UNSUBACK。
     */
    private void sendUnsubAck(
            ChannelHandlerContext context,
            String clientId,
            int packetId
    ) {
        /*
         * 数据库处理期间客户端可能已经断开。
         */
        if (!context.channel().isActive()) {
            return;
        }

        MqttUnsubAckMessage unsubAckMessage =
                MqttMessageBuilders.unsubAck()
                        .packetId(packetId)
                        .build();

        context.writeAndFlush(unsubAckMessage);

        System.out.println(
                "已向客户端发送UNSUBACK,clientId:"
                        + clientId
                        + ",packetId:"
                        + packetId
        );
    }
}