#include <Arduino.h>
#include <esp_now.h>
#include <WiFi.h>


void onDataReceived(const esp_now_recv_info_t *info, const uint8_t *data, int len);

void setup() {
  Serial.begin(9600);
  Serial.println("Hello, Arduino!");

  WiFi.mode(WIFI_STA);
  esp_now_init();
  esp_now_register_recv_cb(onDataReceived);

  // send an example message over espnow to 64:E8:33:86:6B:14
  String exampleMessage = "{\"type\":\"ping\"}";
  uint8_t exampleMac[6] = {0x64, 0xE8, 0x33, 0x86, 0x6B, 0x14};

  esp_now_send(exampleMac, (uint8_t *)exampleMessage.c_str(), exampleMessage.length());
}

void loop() {
  delay(100);
}


void onDataReceived(const esp_now_recv_info_t *info, const uint8_t *data, int len) {
  char macStr[18];
  snprintf(macStr, sizeof(macStr), "%02X:%02X:%02X:%02X:%02X:%02X",
    info->src_addr[0], info->src_addr[1], info->src_addr[2],
    info->src_addr[3], info->src_addr[4], info->src_addr[5]);
  Serial.print(macStr);
  Serial.print(" -> ");
  if (data != nullptr && len > 0) {
    Serial.write(data, len);
  }
  Serial.print("; Length: ");
  Serial.print(len);
  Serial.print("; RSSI: ");
  Serial.println(info->rx_ctrl->rssi);
}
