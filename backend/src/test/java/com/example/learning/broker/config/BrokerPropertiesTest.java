package com.example.learning.broker.config;

import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;

class BrokerPropertiesTest {

    @Test
    void defaultMaximumPacketSizeIs256KiB() {
        BrokerProperties properties = new BrokerProperties();

        assertEquals(256 * 1024, properties.getMaxPacketBytes());
    }

    @Test
    void maximumPacketSizeMustBePositive() {
        BrokerProperties properties = new BrokerProperties();

        assertThrows(
                IllegalArgumentException.class,
                () -> properties.setMaxPacketBytes(0)
        );
    }
}
