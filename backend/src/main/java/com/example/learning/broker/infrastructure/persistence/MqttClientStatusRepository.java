package com.example.learning.broker.infrastructure.persistence;

import org.springframework.data.jpa.repository.JpaRepository;
import org.springframework.data.jpa.repository.Modifying;
import org.springframework.data.jpa.repository.Query;
import org.springframework.data.repository.query.Param;

import java.time.LocalDateTime;
import java.util.List;

/**
 * MQTT客户端状态数据库操作接口。
 *
 * 声明类型：
 * MqttClientStatusRepository。
 *
 * 运行时实际对象：
 * Spring Data JPA自动生成的Repository实现对象。
 *
 * 本接口只负责数据库操作，
 * 不负责处理Netty连接和MQTT报文。
 */
public interface MqttClientStatusRepository
        extends JpaRepository<MqttClientStatusEntity, String> {

    /**
     * 查询当前数据库中标记为在线的客户端。
     *
     * Spring Data JPA会根据方法名自动生成查询。
     */
    List<MqttClientStatusEntity> findAllByOnlineTrue();

    /**
     * 将指定的当前连接标记为离线。
     *
     * 必须同时匹配clientId和connectionId。
     *
     * 返回值：
     * 1表示成功修改了一行；
     * 0表示没有匹配记录，通常说明该clientId已经建立了新连接。
     *
     * @Modifying告诉Spring Data JPA：
     * 这不是普通查询，而是一条UPDATE语句。
     *
     * clearAutomatically用于清理可能已经过期的JPA缓存对象。
     */
    @Modifying(
            flushAutomatically = true,
            clearAutomatically = true
    )
    @Query("""
            UPDATE MqttClientStatusEntity status
            SET status.online = false,
                status.disconnectedAt = :disconnectedAt
            WHERE status.clientId = :clientId
              AND status.connectionId = :connectionId
              AND status.online = true
            """)
    int markOfflineIfCurrentConnection(
            @Param("clientId")
            String clientId,

            @Param("connectionId")
            String connectionId,

            @Param("disconnectedAt")
            LocalDateTime disconnectedAt
    );

    /**
     * Broker启动时，将数据库中遗留的在线状态统一改为离线。
     *
     * 原因：
     * 如果上一次进程被强制关闭，
     * channelInactive()可能没有机会更新数据库。
     *
     * 返回值是本次被修改的客户端数量。
     */
    @Modifying(
            flushAutomatically = true,
            clearAutomatically = true
    )
    @Query("""
            UPDATE MqttClientStatusEntity status
            SET status.online = false,
                status.disconnectedAt = :disconnectedAt
            WHERE status.online = true
            """)
    int markAllOnlineClientsOffline(
            @Param("disconnectedAt")
            LocalDateTime disconnectedAt
    );
}