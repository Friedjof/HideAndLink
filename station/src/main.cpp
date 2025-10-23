#include <Arduino.h>
#include <ArduinoJson.h>
#include <esp_now.h>
#include <WiFi.h>


void onDataReceived(const esp_now_recv_info_t *info, const uint8_t *data, int len);

void setup() {
  Serial.begin(9600);

  WiFi.mode(WIFI_STA);
  esp_now_init();
  esp_now_register_recv_cb(onDataReceived);

  // send an example message over espnow to 64:E8:33:86:6B:14
  String exampleMessage = "{\"type\":\"ping\"}";
  uint8_t exampleMac[6] = {0x64, 0xE8, 0x33, 0x86, 0x6B, 0x14};

  esp_now_send(exampleMac, (uint8_t *)exampleMessage.c_str(), exampleMessage.length());
}

void loop() {
  if (Serial.available()) {
    String input = Serial.readStringUntil('\n');
    input.trim();
    if (input.length() > 0) {
      // Broadcast to all peers (FF:FF:FF:FF:FF:FF)
      uint8_t broadcastMac[6] = {0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF};
      esp_now_send(broadcastMac, (uint8_t *)input.c_str(), input.length());
    }
  }
  delay(100);
}


void onDataReceived(const esp_now_recv_info_t *info, const uint8_t *data, int len) {
  char macStr[18];
  snprintf(macStr, sizeof(macStr), "%02X:%02X:%02X:%02X:%02X:%02X",
    info->src_addr[0], info->src_addr[1], info->src_addr[2],
    info->src_addr[3], info->src_addr[4], info->src_addr[5]);

  String payload;
  payload.reserve(len);

  if (data != nullptr && len > 0) {
    for (int i = 0; i < len; ++i) {
      payload += static_cast<char>(data[i]);
    }
  }

  DynamicJsonDocument doc(256);
  doc["src_mac"] = macStr;
  doc["length"] = len;
  doc["rssi"] = info->rx_ctrl->rssi;
  doc["data"] = payload;

  serializeJson(doc, Serial);
  Serial.println();
}
