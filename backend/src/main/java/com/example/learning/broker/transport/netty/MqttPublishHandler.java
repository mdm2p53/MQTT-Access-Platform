package com.example.learning.broker.transport.netty;

import com.example.learning.broker.application.MessageRouter;
import com.example.learning.broker.application.MqttMessagePersistenceService;
import com.example.learning.broker.domain.BrokerMessage;
import io.netty.channel.ChannelHandler;
import io.netty.channel.ChannelHandlerContext;
import io.netty.channel.SimpleChannelInboundHandler;
import io.netty.handler.codec.mqtt.MqttPublishMessage;
import org.springframework.beans.factory.annotation.Qualifier;
import org.springframework.stereotype.Component;

import java.nio.charset.StandardCharsets;
import java.util.concurrent.Executor;
import java.util.concurrent.RejectedExecutionException;

@Component
@ChannelHandler.Sharable
public class MqttPublishHandler
        extends SimpleChannelInboundHandler<MqttPublishMessage> {
    private final MessageRouter messageRouter;
    private final MqttMessagePersistenceService messagePersistenceService;
    private final Executor databaseExecutor;
    public MqttPublishHandler(
            MessageRouter messageRouter,
            MqttMessagePersistenceService messagePersistenceService,

            @Qualifier("mqttAuthenticationExecutor")
            Executor databaseExecutor
    ) {
        this.messageRouter = messageRouter;
        this.messagePersistenceService = messagePersistenceService;
        this.databaseExecutor = databaseExecutor;
    }

    /**
     * MQTT Decoder解析出PUBLISH报文后，
     * Netty会在EventLoop线程中调用这个方法。
     */
    @Override
    protected void channelRead0(
            ChannelHandlerContext context,
            MqttPublishMessage publishMessage
    ) {
        // 只有已经完成CONNECT认证的连接才能发布消息。
        Boolean authenticated = context.channel()
                .attr(MqttChannelAttributes.AUTHENTICATED)
                .get();

        if (!Boolean.TRUE.equals(authenticated)) {
            System.out.println(
                    "未认证连接发送PUBLISH，连接将被关闭"
            );
            context.close();
            return;
        }

        /*
         * clientId由MqttConnectHandler在认证成功后，
         * 保存到当前Channel的属性中。
         */
        String clientId = context.channel()
                .attr(MqttChannelAttributes.CLIENT_ID)
                .get();

        if (clientId == null) {
            System.out.println(
                    "收到PUBLISH，但当前连接没有clientId"
            );
            context.close();
            return;
        }

        /*
         * username同样由MqttConnectHandler在认证成功后保存。
         *
         * 保存消息历史时，需要记录消息是谁发布的。
         */
        String username = context.channel()
                .attr(MqttChannelAttributes.USERNAME)
                .get();

        if (username == null || username.isBlank()) {
            System.out.println(
                    "收到PUBLISH，但当前连接没有username，clientId:"
                            + clientId
            );
            context.close();
            return;
        }

        /*
         * 1883连接是READ_ONLY，只允许接收消息。
         * 8883连接是FULL_ACCESS，允许发布消息。
         */
        MqttConnectionAccessMode accessMode =
                context.channel()
                        .attr(MqttChannelAttributes.ACCESS_MODE)
                        .get();

        if (accessMode != MqttConnectionAccessMode.FULL_ACCESS) {
            System.out.println(
                    "只读连接不允许发布消息，clientId:"
                            + clientId
            );
            context.close();
            return;
        }

        // 从PUBLISH报文中取得Topic Name。
        String topic =
                publishMessage.variableHeader().topicName();

        // 取得PUBLISH报文固定头中的QoS等级。
        int qos =
                publishMessage.fixedHeader()
                        .qosLevel()
                        .value();

        //当前Broker只完整支持QoS 0。
        if (qos != 0) {
            System.out.println(
                    "当前只支持QoS 0，clientId:"
                            + clientId
                            + ",qos:"
                            + qos
            );
            context.close();
            return;
        }

        boolean retainFlag =
                publishMessage.fixedHeader().isRetain();

        boolean duplicateFlag =
                publishMessage.fixedHeader().isDup();

        /* channelRead0()结束后，
         * SimpleChannelInboundHandler会释放publishMessage。
         *
         * 所以不能把publishMessage或它里面的ByteBuf
         * 直接交给数据库后台线程。
         */
        byte[] payloadBytes =
                new byte[publishMessage.payload().readableBytes()];

        publishMessage.payload().getBytes(
                publishMessage.payload().readerIndex(),
                payloadBytes
        );

        Integer packetId = null;

        System.out.println(
                "收到MQTT PUBLISH，clientId:"
                        + clientId
                        + ",username:"
                        + username
                        + ",topic:"
                        + topic
                        + ",payloadSize:"
                        + payloadBytes.length
        );

        //把阻塞的MySQL操作提交给后台线程池
        try {
            databaseExecutor.execute(
                    () -> saveAndRouteInBackground(
                            context,
                            clientId,
                            username,
                            topic,
                            payloadBytes,
                            qos,
                            retainFlag,
                            duplicateFlag,
                            packetId
                    )
            );
        } catch (RejectedExecutionException exception) {
            System.out.println(
                    "消息数据库任务被拒绝，clientId:"
                            + clientId
            );
            context.close();
        }
    }
        //保存消息到数据库，并在保存成功后路由消息给订阅者。
        private void saveAndRouteInBackground(
            ChannelHandlerContext context,
            String clientId,
            String username,
            String topic,
            byte[] payloadBytes,
            int qos,
            boolean retainFlag,
            boolean duplicateFlag,
            Integer packetId
    ) {
        try {
            Long messageId =
                    messagePersistenceService.saveMessage(
                            clientId,
                            username,
                            topic,
                            payloadBytes,
                            qos,
                            retainFlag,
                            duplicateFlag,
                            packetId
                    );

            /*
             * 数据库保存成功后，
             * 把后续路由任务提交回该连接的Netty EventLoop。
             */
            context.executor().execute(
                    () -> routeSavedMessage(
                            messageId,
                            topic,
                            payloadBytes
                    )
            );
        } catch (RuntimeException exception) {
            /*
             * 保存失败时不进行路由。
             *
             * 关闭连接的操作也切回Netty EventLoop执行。
             */
            context.executor().execute(
                    () -> {
                        System.out.println(
                                "MQTT消息保存失败，clientId:"
                                        + clientId
                                        + ",原因:"
                                        + exception.getMessage()
                        );
                        context.close();
                    }
            );
        }
    }

    private void routeSavedMessage(
            Long messageId,
            String topic,
            byte[] payloadBytes
    ) {
        String payload =
                new String(
                        payloadBytes,
                        StandardCharsets.UTF_8
                );

        BrokerMessage brokerMessage =
                new BrokerMessage(topic, payload);

        System.out.println(
                "MQTT消息已保存，messageId:"
                        + messageId
                        + "，准备开始路由"
        );

        messageRouter.route(brokerMessage);
    }

    @Override
    public void exceptionCaught(
            ChannelHandlerContext context,
            Throwable cause
    ) {
        System.out.println(
                "处理MQTT PUBLISH时发生异常："
                        + cause.getMessage()
        );

        context.close();
    }
}