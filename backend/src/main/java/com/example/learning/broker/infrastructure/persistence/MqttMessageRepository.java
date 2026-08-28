package com.example.learning.broker.infrastructure.persistence;

import org.springframework.data.jpa.repository.JpaRepository;


public interface MqttMessageRepository
        extends JpaRepository<MqttMessageEntity, Long> {
}
