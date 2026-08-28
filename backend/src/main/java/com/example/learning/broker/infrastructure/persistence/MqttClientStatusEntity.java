package com.example.learning.broker.infrastructure.persistence;

import jakarta.persistence.Column;
import jakarta.persistence.Entity;
import jakarta.persistence.Id;
import jakarta.persistence.Table;

import java.time.LocalDateTime;

@Entity
@Table(name = "mqtt_client_status")
public class MqttClientStatusEntity {


    @Id
    @Column(
            name = "client_id",
            nullable = false,
            length = 128
    )
    private String clientId;

    //当前这次Netty连接的唯一编号。
    @Column(
            name = "connection_id",
            nullable = false,
            length = 64
    )
    private String connectionId;

    //客户端登录Broker时使用的用户名
    @Column(
            name = "username",
            nullable = false,
            length = 64
    )
    private String username;

    //客户端当前是否在线
    @Column(
            name = "online",
            nullable = false
    )
    private boolean online;

    //当前连接的权限模式
    @Column(
            name = "access_mode",
            nullable = false,
            length = 16
    )
    private String accessMode;

    //客户端连接到的Broker监听端口。
    @Column(
            name = "listener_port",
            nullable = false
    )
    private int listenerPort;

    //客户端的远程网络地址。
    @Column(
            name = "remote_address",
            length = 255
    )
    private String remoteAddress;

    //最近一次成功上线的时间
    @Column(
            name = "connected_at",
            nullable = false
    )
    private LocalDateTime connectedAt;

    //最近一次断开的时间
    @Column(name = "disconnected_at")
    private LocalDateTime disconnectedAt;

    //数据库记录最后更新时间
    @Column(
            name = "updated_at",
            nullable = false,
            insertable = false,
            updatable = false
    )
    private LocalDateTime updatedAt;

    //Hibernate从数据库读取数据时使用
    protected MqttClientStatusEntity() {
    }

    //客户端第一次上线、数据库还没有该clientId时使用
    public MqttClientStatusEntity(
            String clientId,
            String connectionId,
            String username,
            String accessMode,
            int listenerPort,
            String remoteAddress,
            LocalDateTime connectedAt
    ) {
        this.clientId = clientId;

        //其余上线字段统一交给markOnline()设置，
        markOnline(
                connectionId,
                username,
                accessMode,
                listenerPort,
                remoteAddress,
                connectedAt
        );
    }

    //客户端重新上线时更新当前状态
    public void markOnline(
            String connectionId,
            String username,
            String accessMode,
            int listenerPort,
            String remoteAddress,
            LocalDateTime connectedAt
    ) {
        this.connectionId = connectionId;
        this.username = username;
        this.online = true;
        this.accessMode = accessMode;
        this.listenerPort = listenerPort;
        this.remoteAddress = remoteAddress;
        this.connectedAt = connectedAt;
        this.disconnectedAt = null;
    }

    public String getClientId() {
        return clientId;
    }

    public String getConnectionId() {
        return connectionId;
    }

    public String getUsername() {
        return username;
    }

    public boolean isOnline() {
        return online;
    }

    public String getAccessMode() {
        return accessMode;
    }

    public int getListenerPort() {
        return listenerPort;
    }

    public String getRemoteAddress() {
        return remoteAddress;
    }

    public LocalDateTime getConnectedAt() {
        return connectedAt;
    }

    public LocalDateTime getDisconnectedAt() {
        return disconnectedAt;
    }

    public LocalDateTime getUpdatedAt() {
        return updatedAt;
    }
}