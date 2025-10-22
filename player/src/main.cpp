#include <Arduino.h>
#include <esp_now.h>
#include <WiFi.h>

#include <GameController.hpp>
#include <LinkService.hpp>

void onDataReceived(const esp_now_recv_info_t *info, const uint8_t *data, int len);

LinkService linkService;
GameController gameController(linkService);


void setup() {
  Serial.begin(115200);
  gameController.begin();
  linkService.begin();

  esp_now_register_recv_cb(onDataReceived);
}

void loop() {
  gameController.update();
}


void onDataReceived(const esp_now_recv_info_t *info, const uint8_t *data, int len) {
  JsonDocument doc;
  DeserializationError error = deserializeJson(doc, data, len);
  if (error) {
    Serial.print("Failed to deserialize JSON: ");
    Serial.println(error.c_str());
    return;
  }

  std::array<uint8_t, 6> mac;
  memcpy(mac.data(), info->src_addr, 6);
  gameController.receive(mac, doc);
}
