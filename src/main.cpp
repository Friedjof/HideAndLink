#include <Arduino.h>
#include <esp_now.h>
#include <WiFi.h>

#include "link.hpp"

Link linkInstance;

void IRAM_ATTR onDataReceived(const esp_now_recv_info_t *info, const uint8_t *data, int len) {
  linkInstance.receive(info, data, len);
}

void setup() {
  Serial.begin(115200);

  linkInstance.setup();
  esp_err_t status = esp_now_register_recv_cb(onDataReceived);
  if (status != ESP_OK) {
    Serial.printf("Failed to register ESP-NOW callback: %d\n", status);
  }
}

void loop() {
  linkInstance.run();
}
