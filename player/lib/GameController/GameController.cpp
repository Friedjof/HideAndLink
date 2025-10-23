#include "GameController.hpp"

GameController::GameController(LinkService& linkService) : linkService(linkService) {
}

void GameController::receive(const std::array<uint8_t, 6>& mac, JsonDocument& doc) {
  MessageType msgType = static_cast<MessageType>(doc["type"] | 0);

  Serial.printf("Received message type %d from %02X:%02X:%02X:%02X:%02X:%02X\n",
                static_cast<int>(msgType),
                mac[0], mac[1], mac[2], mac[3], mac[4], mac[5]);

  // process only if sender is a registered player
  if (!this->isPlayer(mac)) {
    Serial.printf("Unknown player %02X:%02X:%02X:%02X:%02X:%02X\n",
                  mac[0], mac[1], mac[2], mac[3], mac[4], mac[5]);
    return;
  }

  // check if game key is valid
  if (!doc["gameKey"].is<String>() || !this->checkGameKey(doc["gameKey"].as<String>().c_str())) {
    Serial.printf("Invalid game key from %02X:%02X:%02X:%02X:%02X:%02X\n",
                  mac[0], mac[1], mac[2], mac[3], mac[4], mac[5]);
    return;
  }

  // handle message based on type
  switch (msgType) {
    case MessageType::HEARTBEAT: {
      if (doc["state"].is<int>() && doc["uptime"].is<uint64_t>()) {
        this->updatePlayerInfo(mac, static_cast<GameState>(doc["state"].as<int>()), doc["uptime"].as<uint64_t>());
        Serial.printf("Heartbeat received from %02X:%02X:%02X:%02X:%02X:%02X\n",
                      mac[0], mac[1], mac[2], mac[3], mac[4], mac[5]);
      }
      break;
    } case MessageType::FOUND_PLAYER: {
      this->playerFound(mac);
      break;
    } case MessageType::START_GAME: {
      // Handle start game message if needed
      break;
    } default:
      break;
  }
}

void GameController::begin() {
}

void GameController::update() {
  if (millis() - lastHeartbeatTime >= HEARTBEAT_INTERVAL_MS) {
    this->sendHeartbeat();
    lastHeartbeatTime = millis();

    Serial.println("Heartbeat sent");
  }
}

void GameController::startGame(uint64_t gameDurationSeconds, uint64_t countdownStartSeconds, const uint8_t gameKey[32]) {
  this->gameDuration = gameDurationSeconds * 1000;
  this->countdownStart = countdownStartSeconds * 1000;
  memcpy(this->gameKey, gameKey, 32);
}

void GameController::sendHeartbeat() {
  JsonDocument doc;
  doc["type"] = static_cast<int>(MessageType::HEARTBEAT);
  doc["state"] = static_cast<int>(this->currentState);
  doc["uptime"] = millis();
  doc["gameKey"] = String((const char*)this->gameKey);

  // Serialize JSON to buffer
  char buffer[256];
  size_t len = serializeJson(doc, buffer, sizeof(buffer));

  // Send the heartbeat message
  linkService.send(nullptr, reinterpret_cast<const uint8_t*>(buffer), len);
}

bool GameController::checkGameKey(const char* key) {
  if (key == nullptr || strlen(key) != 32) {
    return false;
  }
  return strncmp(reinterpret_cast<const char*>(this->gameKey), key, 32) == 0;
}

bool GameController::isPlayer(const std::array<uint8_t, 6>& mac) {
  return players.find(mac) != players.end();
}

bool GameController::updatePlayerInfo(const std::array<uint8_t, 6>& mac, GameState status, uint64_t uptime) {
  auto it = this->players.find(mac);
  if (it != this->players.end()) {
    it->second.status = status;
    it->second.uptime = uptime;
    it->second.lastSeen = millis();
    return true;
  }
  return false;
}

bool GameController::playerFound(const std::array<uint8_t, 6>& mac) {
  auto it = this->players.find(mac);
  if (it != this->players.end()) {
    it->second.foundByMe = true;
    return true;
  }
  return false;
}
