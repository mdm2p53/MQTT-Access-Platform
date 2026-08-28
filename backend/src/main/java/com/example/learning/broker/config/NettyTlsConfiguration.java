package com.example.learning.broker.config;

import io.netty.handler.ssl.ClientAuth;
import io.netty.handler.ssl.SslContext;
import io.netty.handler.ssl.SslContextBuilder;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

import javax.net.ssl.SSLException;
import java.nio.file.Files;
import java.nio.file.Path;


@Configuration
public class NettyTlsConfiguration {
    @Bean
    @ConditionalOnProperty(prefix = "broker.mqtt.tls",name = "enabled",havingValue = "true")
    public SslContext mqttServerSslContext(BrokerTlsProperties tlsProperties)throws SSLException{
        Path certificatePath = requireRegularFile(
                tlsProperties.getCertificatePath(),"服务器证书"
            );
        Path privateKeyPath = requireRegularFile(
                tlsProperties.getPrivateKeyPath(),"服务器私钥"
            );
        String privateKeyPassword =
                tlsProperties.getPrivateKeyPassword();

        if (privateKeyPassword == null
                || privateKeyPassword.isBlank()) {

            throw new IllegalStateException(
                    "TLS 已启用，但没有设置服务器私钥密码。"
                            + "请设置环境变量 BROKER_TLS_KEY_PASSWORD"
            );
        }
         SslContextBuilder sslContextBuilder =
                SslContextBuilder.forServer(
                        certificatePath.toFile(),
                        privateKeyPath.toFile(),
                        privateKeyPassword
                )
                .protocols("TLSv1.3", "TLSv1.2");
        if (tlsProperties.isClientCertificateRequired()){
            Path trustedClientPath =
            requireRegularFile(tlsProperties.getTrustedClientCaCertificatePath(),"受信任客户端CA证书");
            sslContextBuilder.trustManager(trustedClientPath.toFile());
            sslContextBuilder.clientAuth(ClientAuth.REQUIRE);
        }else{
            sslContextBuilder.clientAuth(ClientAuth.NONE);
        }
        return sslContextBuilder.build();
    }
    private Path requireRegularFile(String configuredPath,String description) {
        if (configuredPath == null || configuredPath.isBlank()) {
            throw new IllegalStateException(
                    description + "路径不能为空"
            );
        }
        Path resolvedPath = Path.of(configuredPath)
                .toAbsolutePath()
                .normalize();
        if (!Files.isRegularFile(resolvedPath)) {
            throw new IllegalStateException(
                    description
                            + "不存在或不是普通文件："
                            + resolvedPath
            );
        }

        return resolvedPath;
    }
}
