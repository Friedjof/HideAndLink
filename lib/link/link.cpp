#include "link.hpp"
#include <ArduinoJson.h>

namespace {
constexpr uint8_t BROADCAST_ADDRESS[6] = {0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF};
constexpr int8_t RSSI_MIN_DBM = -90;
constexpr int8_t RSSI_MAX_DBM = -30;
}

Link::Link() {
  // Constructor implementation
}

Link::~Link() {
  // Destructor implementation
}

void Link::setup() {
  WiFi.mode(WIFI_STA);
  if (esp_now_init() != ESP_OK) {
    Serial.println("Error initializing ESP-NOW");
    ESP.restart();
  }

  // Setup BROADCAST peer
  esp_now_peer_info_t peerInfo = {};
  memset(peerInfo.peer_addr, 0xFF, 6); // Set to broadcast address
  peerInfo.channel = 0;                // Use the current channel
  peerInfo.encrypt = false;            // No encryption
  peerInfo.ifidx = WIFI_IF_STA;        // Use the STA interface
  if (esp_now_add_peer(&peerInfo) != ESP_OK) {
    Serial.println("Failed to add peer");
    ESP.restart();
  }

  Serial.println("ESP-NOW initialized");
}

void Link::run() {
  if (millis() - this->lastHeartbeatTime >= HEARTBEAT_INTERVAL) {
    this->heartbeat();
  }
}

void Link::receive(const esp_now_recv_info_t* info, const uint8_t* data, int len) {
  String jsonString;
  for (int i = 0; i < len; i++) {
    jsonString += static_cast<char>(data[i]);
  }

  JsonDocument doc;
  DeserializationError error = deserializeJson(doc, jsonString);
  if (error) {
    Serial.println("Failed to parse JSON");
    return;
  }

  LinkMessageType msgType = static_cast<LinkMessageType>(doc["type"] || 0);
  
  if (info && info->rx_ctrl) {
    int8_t rssi = info->rx_ctrl->rssi;
    this->linkScore = this->mapRssiToScore(rssi);
    Serial.printf("Link quality (RSSI): %d dBm\n", static_cast<int>(rssi));
    Serial.printf("Link score: %u / 255\n", this->linkScore);
  }

  if (msgType == LinkMessageType::HEARTBEAT) {
    Serial.println("Heartbeat received");
  }
}

bool Link::send(const uint8_t* peer_addr, String data, LinkMessageType type) {
  JsonDocument doc;
  doc["type"] = static_cast<int>(type);
  doc["data"] = data;

  String jsonString;
  serializeJson(doc, jsonString);

  esp_err_t result = esp_now_send(peer_addr, (const uint8_t*)jsonString.c_str(), jsonString.length());
  return result == ESP_OK;
}

bool Link::broadcast(String data, LinkMessageType type) {
  return this->send(BROADCAST_ADDRESS, data, type);
}

void Link::heartbeat() {
  this->broadcast("", LinkMessageType::HEARTBEAT);
  this->lastHeartbeatTime = millis();
  Serial.println("Heartbeat sent");
}

uint8_t Link::mapRssiToScore(int8_t rssi) const {
  if (rssi <= RSSI_MIN_DBM) {
    return 0;
  }
  if (rssi >= RSSI_MAX_DBM) {
    return 255;
  }
  int scaled = static_cast<int>(rssi - RSSI_MIN_DBM) * 255;
  scaled /= (RSSI_MAX_DBM - RSSI_MIN_DBM);
  return static_cast<uint8_t>(scaled);
}

uint8_t Link::getLinkScore() const {
  return this->linkScore;
}
