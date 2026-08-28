package com.example.learning.broker.application;

import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;

import org.springframework.stereotype.Component;

import com.example.learning.broker.transport.ClientConnection;
@Component
//在线连接表
public class ConnectionRegistry {
    private final Map<String,ClientConnection> connections=new ConcurrentHashMap<>();
    public void register(ClientConnection connection){
        connections.put(connection.clientId(),
        connection);
    }

    public ClientConnection find(String clientId){
        return connections.get(clientId);
    }
    public void remove(String clientId){
        connections.remove(clientId);
    }
    public int count(){
        return connections.size();
    }
}
