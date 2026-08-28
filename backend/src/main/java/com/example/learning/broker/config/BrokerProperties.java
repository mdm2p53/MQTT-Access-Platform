package com.example.learning.broker.config;

import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.stereotype.Component;
@Component
@ConfigurationProperties(prefix = "broker.mqtt")
public class BrokerProperties {
    private int port = 1883;
    private int maxPacketBytes = 256 * 1024;

    public int getPort() {
        return port;
    }

    public void setPort(int port) {
        this.port = port;
    }

    public int getMaxPacketBytes() {
        return maxPacketBytes;
    }

    public void setMaxPacketBytes(int maxPacketBytes) {
        if (maxPacketBytes <= 0) {
            throw new IllegalArgumentException(
                    "broker.mqtt.max-packet-bytes必须大于0"
            );
        }
        this.maxPacketBytes = maxPacketBytes;
    }
}
