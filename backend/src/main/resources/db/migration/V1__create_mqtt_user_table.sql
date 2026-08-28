-- MQTT 用户表：保存允许登录 Broker 的用户。
CREATE TABLE mqtt_user
(
    -- 数据库内部主键，与 MQTT 的 clientId 不是一回事。
    id BIGINT NOT NULL AUTO_INCREMENT,
    -- MQTT CONNECT 报文里的用户名。
    username VARCHAR(64) NOT NULL,
    -- 保存加密后的密码，绝对不能保存明文密码。
    password_hash VARCHAR(255) NOT NULL,
    -- 是否允许该用户登录 Broker。
    enabled BOOLEAN NOT NULL DEFAULT TRUE,
    -- 该用户的创建时间。
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    -- 修改用户信息时自动更新时间。
    updated_at TIMESTAMP NOT NULL
        DEFAULT CURRENT_TIMESTAMP
        ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    -- 用户名不能重复。
    CONSTRAINT uk_mqtt_user_username UNIQUE (username)
);