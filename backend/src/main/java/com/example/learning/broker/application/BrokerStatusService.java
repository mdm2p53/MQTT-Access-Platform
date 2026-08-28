package com.example.learning.broker.application;

import com.example.learning.broker.domain.BrokerStatus;
import org.springframework.stereotype.Service;
@Service
public class BrokerStatusService {
    private final ConnectionRegistry connectionRegistry;
    public BrokerStatusService (
        ConnectionRegistry connectionRegistry
    ){
        this.connectionRegistry=connectionRegistry;
    }
    public BrokerStatus getStatus(){
        return new BrokerStatus("RUNNING",connectionRegistry.count());
    }
}