package com.example.learning.broker.transport.netty;

import io.netty.util.AttributeKey;

/**
 * MQTT连接上保存的状态标签。
 * 每个Netty Channel都有自己独立的一份属性值。
 * 这个类只定义标签名称，不负责给标签赋值。
 */
public final class MqttChannelAttributes {

    /**
     * MQTT客户端标识。
     *
     * 来源：CONNECT报文中的clientId。
     */
    public static final AttributeKey<String> CLIENT_ID =
            AttributeKey.valueOf(
                    MqttChannelAttributes.class,
                    "clientId"
            );

    //已通过数据库认证的MQTT用户名
    public static final AttributeKey<String> USERNAME =
            AttributeKey.valueOf(
                    MqttChannelAttributes.class,
                    "username"
            );

    public static final AttributeKey<MqttConnectionAccessMode>
        ACCESS_MODE = AttributeKey.valueOf(
                MqttChannelAttributes.class,
                "accessMode"
        );

    //当前连接是否已经完成用户名密码认证。
    public static final AttributeKey<Boolean> AUTHENTICATED =
            AttributeKey.valueOf(
                    MqttChannelAttributes.class,
                    "authenticated"
            );

    //当前连接是否已经提交过CONNECT报文
    public static final AttributeKey<Boolean> CONNECT_RECEIVED =
            AttributeKey.valueOf(
                    MqttChannelAttributes.class,
                    "connectReceived"
            );

    private MqttChannelAttributes() {
    }
}