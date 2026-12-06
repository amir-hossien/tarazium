package io.github.amirhossien.tarazium.business;

import org.junit.jupiter.api.Test;

import static org.junit.jupiter.api.Assertions.assertEquals;

class StatusControllerTest {

    @Test
    void given_status_controller_when_status_is_requested_then_business_service_is_available() {
        assertEquals(new StatusController.ServiceStatus("business-service", "available"),
            new StatusController().status());
    }
}
