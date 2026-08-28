-- MQTT客户端当前状态表。
--
-- 每个clientId只保存一行，
-- 用于记录客户端当前是否在线以及最近一次上下线信息。
--
-- 本表不能代替内存中的ConnectionRegistry，
-- 因为数据库无法保存真实的Netty Channel。
CREATE TABLE mqtt_client_status
(
    -- MQTT客户端标识。
    --
    -- 同一个clientId只有一条当前状态记录，
    -- 所以直接作为主键。
    client_id VARCHAR(128) NOT NULL,

    -- 当前这次Netty连接的唯一编号。
    --
    -- 它用于区分同一个clientId的不同连接。
    -- 如果旧连接稍后才断开，不能把新连接错误地改成离线。
    connection_id VARCHAR(64) NOT NULL,

    -- 客户端登录时使用的用户名。
    username VARCHAR(64) NOT NULL,

    -- 当前是否在线。
    online BOOLEAN NOT NULL DEFAULT FALSE,

    -- 当前连接的权限模式：
    -- READ_ONLY表示1883只读连接；
    -- FULL_ACCESS表示8883完整权限连接。
    access_mode VARCHAR(16) NOT NULL,

    -- 客户端连接到的Broker监听端口，例如1883或8883。
    listener_port SMALLINT UNSIGNED NOT NULL,

    -- 客户端的远程地址，一般包含IP和临时端口。
    --
    -- 示例：
    -- /127.0.0.1:52136
    remote_address VARCHAR(255) NULL,

    -- 最近一次成功上线的时间。
    connected_at TIMESTAMP(6) NOT NULL
        DEFAULT CURRENT_TIMESTAMP(6),

    -- 最近一次断开的时间。
    --
    -- 当前在线时为NULL，断开后写入实际时间。
    disconnected_at TIMESTAMP(6) NULL,

    -- 当前状态记录最后发生变化的时间。
    updated_at TIMESTAMP(6) NOT NULL
        DEFAULT CURRENT_TIMESTAMP(6)
        ON UPDATE CURRENT_TIMESTAMP(6),

    PRIMARY KEY (client_id),

    -- 当前一条真实连接只能属于一个客户端状态。
    UNIQUE INDEX uk_mqtt_client_status_connection
        (connection_id),

    -- 方便快速查询所有在线客户端。
    INDEX idx_mqtt_client_status_online
        (online),

    -- 方便查询某个用户当前使用的客户端。
    INDEX idx_mqtt_client_status_username
        (username),

    CONSTRAINT chk_mqtt_client_status_access_mode
        CHECK (
            access_mode IN ('READ_ONLY', 'FULL_ACCESS')
        ),

    CONSTRAINT chk_mqtt_client_status_listener_port
        CHECK (
            listener_port BETWEEN 1 AND 65535
        )
);