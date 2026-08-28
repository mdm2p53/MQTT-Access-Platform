package com.example.learning.broker.application;

import com.example.learning.broker.domain.Subscription;
import java.util.ArrayList;
import java.util.List;
import java.util.Objects;
import java.util.concurrent.CopyOnWriteArrayList;

import org.springframework.stereotype.Component;
//保存，寻找订阅
@Component
public class SubscriptionRegistry {
    private final CopyOnWriteArrayList<Subscription> subscriptions=new CopyOnWriteArrayList<>();
    public void add(Subscription subscription){
        subscriptions.addIfAbsent(subscription);
    }
    public boolean remove(
            String clientId,
            String topicFilter
    ) {
        return subscriptions.removeIf(
                subscription ->
                        Objects.equals(
                                subscription.clientId(),
                                clientId
                        )
                        && Objects.equals(
                                subscription.topicFilter(),
                                topicFilter
                        )
        );
    }
    public List<Subscription>findMatching(String topic){
        List<Subscription> matches=new ArrayList<>();
        for (Subscription subscription:subscriptions){
            if (topic.equals(subscription.topicFilter())){
                matches.add(subscription);
            }
        }
        return List.copyOf(matches);
    }

}
