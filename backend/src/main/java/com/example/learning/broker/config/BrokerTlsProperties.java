package com.example.learning.broker.config;

import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.stereotype.Component;

@Component
@ConfigurationProperties(prefix = "broker.mqtt.tls")
public class BrokerTlsProperties {
     private boolean enabled = false;
    private int port = 8883;
    private String certificatePath;
    private String privateKeyPath;
    private String privateKeyPassword;
    private boolean clientCertificateRequired = false;
    private String trustedClientCaCertificatePath;

    public boolean isEnabled() {
        return enabled;
    }

    public void setEnabled(boolean enabled) {
        this.enabled = enabled;
    }

    public int getPort() {
        return port;
    }

    public void setPort(int port) {
        this.port = port;
    }

    public String getCertificatePath() {
        return certificatePath;
    }

    public void setCertificatePath(String certificatePath) {
        this.certificatePath = certificatePath;
    }

    public String getPrivateKeyPath() {
        return privateKeyPath;
    }

    public void setPrivateKeyPath(String privateKeyPath) {
        this.privateKeyPath = privateKeyPath;
    }

    public String getPrivateKeyPassword() {
        return privateKeyPassword;
    }

    public void setPrivateKeyPassword(String privateKeyPassword) {
        this.privateKeyPassword = privateKeyPassword;
    }
        public boolean isClientCertificateRequired() {
        return clientCertificateRequired;
    }

    public void setClientCertificateRequired(
            boolean clientCertificateRequired
    ) {
        this.clientCertificateRequired =
                clientCertificateRequired;
    }

    public String getTrustedClientCaCertificatePath() {
        return trustedClientCaCertificatePath;
    }

    public void setTrustedClientCaCertificatePath(
            String trustedClientCaCertificatePath
    ) {
        this.trustedClientCaCertificatePath =
                trustedClientCaCertificatePath;
    }
}
