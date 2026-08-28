package com.example.learning.broker.application;

import com.example.learning.broker.infrastructure.persistence.MqttUserEntity;
import com.example.learning.broker.infrastructure.persistence.MqttUserRepository;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.stereotype.Service;

import java.util.Optional;

//MQTT用户名密码认证业务类,这个类负责判断用户名和密码是否允许登录
@Service
public class MqttUserAuthenticationService {
    private final MqttUserRepository userRepository;
    private final PasswordEncoder passwordEncoder;
    public MqttUserAuthenticationService(
            MqttUserRepository userRepository,
            PasswordEncoder passwordEncoder
    ) {
        this.userRepository = userRepository;
        this.passwordEncoder = passwordEncoder;
    }

    public MqttUserAuthenticationResult authenticate(String username, String rawPassword) {
        String normalizedUsername =
            username == null?null:username.trim();
        // 用户名或密码为空时，不能查询数据库
       if(normalizedUsername==null
            ||normalizedUsername.isBlank()
            ||normalizedUsername.length()>64
            ||rawPassword==null
            ||rawPassword.isBlank()
       ){
        return MqttUserAuthenticationResult.BAD_CREDENTIALS;
       }
        // Repository根据用户名查询数据库。
        Optional<MqttUserEntity> userOptional =
                userRepository.findByUsername(normalizedUsername);

        // Optional为空，表示数据库里没有这个用户。
        if (userOptional.isEmpty()) {
            return MqttUserAuthenticationResult.USER_NOT_FOUND;
        }

        // 从Optional盒子中取出真正的用户对象。
        MqttUserEntity user = userOptional.get();
        boolean passwordCorrect =
            passwordEncoder.matches(rawPassword,user.getPasswordHash());
        //如果不正确返回BAD_CREDENTIALS
        if (!passwordCorrect){
            return MqttUserAuthenticationResult.BAD_CREDENTIALS;
        }
        //如果用户被禁了返回DISABLED
        if (!user.isEnabled()) {
            return MqttUserAuthenticationResult.DISABLED;
        }
        // 客户端明文密码是否与数据库中的密码哈希匹配。
        return MqttUserAuthenticationResult.SUCCESS;

    }
}