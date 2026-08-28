package com.example.learning.broker.transport;

import com.example.learning.broker.domain.BrokerMessage;

public interface ClientConnection {
    String clientId();
    void send(BrokerMessage message);
    void close();

}
