package com.example.learning.broker.application;

import com.example.learning.broker.infrastructure.persistence.MqttUserEntity;
import com.example.learning.broker.infrastructure.persistence.MqttUserRepository;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Service;

/**
 * MQTT用户管理业务类。
 *
 * 当前只负责创建MQTT用户。
 *
 * 它不负责处理HTTP请求，也不负责处理MQTT报文。
 */
@Service
public class MqttUserManagementService {

    /**
     * 负责查询和保存用户。
     */
    private final MqttUserRepository userRepository;

    /**
     * 负责把明文密码转换成BCrypt哈希。
     */
    private final PasswordEncoder passwordEncoder;

    /**
     * Spring创建本类时，通过构造方法注入两个依赖。
     */
    public MqttUserManagementService(
            MqttUserRepository userRepository,
            PasswordEncoder passwordEncoder
    ) {
        this.userRepository = userRepository;
        this.passwordEncoder = passwordEncoder;
    }

    /**
     * 创建一个可以登录Broker的MQTT用户。
     *
     * @param username 用户名
     * @param rawPassword 用户输入的明文密码
     * @return MySQL为新用户生成的主键id
     */
    public Long createUser(String username, String rawPassword) {

        // 去掉用户名两端无意义的空格。
        String normalizedUsername =
                username == null ? null : username.trim();

        // 数据库username列不允许为空。
        if (normalizedUsername == null
                || normalizedUsername.isBlank()) {
            throw new IllegalArgumentException("用户名不能为空");
        }

        // 数据库username列最大长度是64。
        if (normalizedUsername.length() > 64) {
            throw new IllegalArgumentException(
                    "用户名长度不能超过64个字符"
            );
        }

        // 当前学习项目要求密码不能为空。
        if (rawPassword == null || rawPassword.isBlank()) {
            throw new IllegalArgumentException("密码不能为空");
        }

        // 先查询数据库，避免创建重复用户名。
        if (userRepository
                .findByUsername(normalizedUsername)
                .isPresent()) {
            throw new IllegalArgumentException("用户名已经存在");
        }

        // 把明文密码转换为不可逆的BCrypt哈希。
        String passwordHash =
                passwordEncoder.encode(rawPassword);

        // 此时只是创建了一个普通Java对象，还没有写入数据库。
        MqttUserEntity user = new MqttUserEntity(
                normalizedUsername,
                passwordHash,
                true
        );

        // save()让Hibernate生成INSERT SQL并写入MySQL。
        // 返回的savedUser中已经包含MySQL生成的id。
        MqttUserEntity savedUser =
                userRepository.save(user);

        return savedUser.getId();
    }
}