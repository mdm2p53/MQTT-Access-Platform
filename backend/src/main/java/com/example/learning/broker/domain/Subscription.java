package com.example.learning.broker.domain;

public record Subscription (
    String clientId,
    String topicFilter){
}
