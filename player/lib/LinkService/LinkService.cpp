#include "LinkService.hpp"

LinkService::LinkService() {
}

void LinkService::begin() {
  WiFi.mode(WIFI_STA);
  WiFi.setChannel(0);

  if (esp_now_init() != ESP_OK) {
    Serial.println("Error initializing ESP-NOW");
    return;
  }

  esp_now_peer_info_t peerInfo = {};
  memcpy(peerInfo.peer_addr, BCAST, 6);
  peerInfo.channel = 0;
  peerInfo.encrypt = false;
  peerInfo.ifidx = WIFI_IF_STA;

  if (esp_now_add_peer(&peerInfo) != ESP_OK) {
    Serial.println("Failed to add peer");
    return;
  }
}

void LinkService::send(const uint8_t * mac, const uint8_t *data, int len) {
  const uint8_t *targetMac = mac ? mac : BCAST;
  esp_err_t result = esp_now_send(targetMac, data, len);
  if (result != ESP_OK) {
    Serial.print("Error sending data: ");
    Serial.println(result);
  }
}
