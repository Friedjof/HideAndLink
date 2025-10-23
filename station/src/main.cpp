#include <Arduino.h>
#include <ArduinoJson.h>
#include <esp_now.h>
#include <WiFi.h>
#include <cstring>


void onDataReceived(const esp_now_recv_info_t *info, const uint8_t *data, int len);
void onDataSent(const wifi_tx_info_t *info, esp_now_send_status_t status);

static uint8_t lastSendMac[ESP_NOW_ETH_ALEN] = {0};
static bool hasLastSendMac = false;

void setup() {
  Serial.begin(9600);

  WiFi.mode(WIFI_STA);
  esp_now_init();
  esp_now_register_recv_cb(onDataReceived);
  esp_now_register_send_cb(onDataSent);

  esp_now_peer_info_t broadcastPeer{};
  memset(&broadcastPeer.peer_addr, 0xFF, ESP_NOW_ETH_ALEN);
  broadcastPeer.channel = 0;
  broadcastPeer.ifidx = WIFI_IF_STA;
  broadcastPeer.encrypt = false;
  esp_now_add_peer(&broadcastPeer);

  // send an example message over espnow to 64:E8:33:86:6B:14
  String exampleMessage = "{\"type\":\"ping\"}";
  uint8_t exampleMac[6] = {0x64, 0xE8, 0x33, 0x86, 0x6B, 0x14};

  esp_now_peer_info_t examplePeer{};
  memset(&examplePeer, 0, sizeof(examplePeer));
  memcpy(examplePeer.peer_addr, exampleMac, ESP_NOW_ETH_ALEN);
  examplePeer.channel = 0;
  examplePeer.ifidx = WIFI_IF_STA;
  examplePeer.encrypt = false;
  esp_now_add_peer(&examplePeer);

  memcpy(lastSendMac, exampleMac, ESP_NOW_ETH_ALEN);
  hasLastSendMac = true;
  esp_now_send(exampleMac, (uint8_t *)exampleMessage.c_str(), exampleMessage.length());
}

void loop() {
  if (Serial.available()) {
    String input = Serial.readStringUntil('\n');
    input.trim();
    if (input.length() > 0) {
      // Broadcast to all peers (FF:FF:FF:FF:FF:FF)
      uint8_t broadcastMac[6] = {0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF};
      memcpy(lastSendMac, broadcastMac, ESP_NOW_ETH_ALEN);
      hasLastSendMac = true;
      esp_err_t result = esp_now_send(broadcastMac, (uint8_t *)input.c_str(), input.length());

      JsonDocument queuedDoc;
      queuedDoc["event"] = "tx_queued";
      queuedDoc["length"] = input.length();
      queuedDoc["status"] = result == ESP_OK ? "ok" : "error";
      if (result != ESP_OK) {
        queuedDoc["error_code"] = result;
        queuedDoc["error_name"] = esp_err_to_name(result);
      }
      queuedDoc["data"] = input;
      serializeJson(queuedDoc, Serial);
      Serial.println();
    }
  }
  delay(10);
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

  JsonDocument doc;
  doc["src_mac"] = macStr;
  doc["length"] = len;
  doc["rssi"] = info->rx_ctrl->rssi;
  doc["data"] = payload;

  serializeJson(doc, Serial);
  Serial.println();
}


void onDataSent(const wifi_tx_info_t *info, esp_now_send_status_t status) {
  char macStr[18] = "FF:FF:FF:FF:FF:FF";
  if (hasLastSendMac) {
    snprintf(macStr, sizeof(macStr), "%02X:%02X:%02X:%02X:%02X:%02X",
      lastSendMac[0], lastSendMac[1], lastSendMac[2],
      lastSendMac[3], lastSendMac[4], lastSendMac[5]);
  }

  JsonDocument doc;
  doc["event"] = "tx_result";
  doc["dst_mac"] = macStr;
  doc["status"] = status == ESP_NOW_SEND_SUCCESS ? "success" : "fail";

  serializeJson(doc, Serial);
  Serial.println();
}
