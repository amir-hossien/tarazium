package io.github.amirhossien.tarazium.business;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
class StatusController {

    @GetMapping("/internal/v1/status")
    ServiceStatus status() {
        return new ServiceStatus("business-service", "available");
    }

    record ServiceStatus(String service, String status) {}
}
