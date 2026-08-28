package com.example.learning.broker.infrastructure.persistence;

import org.springframework.data.jpa.repository.JpaRepository;

import java.util.Optional;

//MQTT用户数据库访问接口，负责从mqtt_user表查询或保存用户数据。
public interface MqttUserRepository
        extends JpaRepository<MqttUserEntity, Long> {
    Optional<MqttUserEntity> findByUsername(String username);
}