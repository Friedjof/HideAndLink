#ifndef GAME_CONTROLLER_HPP
#define GAME_CONTROLLER_HPP

#include <Arduino.h>
#include <map>
#include <ArduinoJson.h>

#include <LinkService.hpp>

#define HEARTBEAT_INTERVAL_MS 1000


enum class MessageType {
  HEARTBEAT = 0,
  FOUND_PLAYER = 1,
  START_GAME = 2
};


enum class GameState {
  IDLE = 0,
  SEARCHING = 1,
  HIDING = 2,
  TIMEOUT = 3,
  GAMEOVER = 4
};


typedef struct {
  GameState status;
  uint64_t uptime;
  uint64_t lastSeen;
  bool foundByMe;
} PlayerInfo;


class GameController {
private:
  LinkService& linkService;

  // control information
  uint64_t lastHeartbeatTime = 0;

  // game information
  GameState currentState = GameState::IDLE;
  uint64_t startTime = 0;
  uint64_t foundTime = 0;
  uint64_t gameDuration = 0;
  uint64_t countdownStart = 0;
  std::map<std::array<uint8_t, 6>, PlayerInfo> players;

  uint8_t gameKey[32] = {0};

  void startGame(uint64_t gameDurationSeconds, uint64_t countdownStartSeconds, const uint8_t gameKey[32]);
  void sendHeartbeat();

  bool checkGameKey(const char* key);
  bool isPlayer(const std::array<uint8_t, 6>& mac);
  bool updatePlayerInfo(const std::array<uint8_t, 6>& mac, GameState status, uint64_t uptime);
  bool playerFound(const std::array<uint8_t, 6>& mac);

public:
  GameController(LinkService& linkService);

  void receive(const std::array<uint8_t, 6>& mac, JsonDocument& doc);
  void begin();
  void update();
};

#endif // GAME_CONTROLLER_HPP
