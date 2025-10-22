// +----------------------------------------------------------
// | ESP NOW Link for HideAndLink
// +----------------------------------------------------------
#ifndef HIDEANDLINK_LIB_LINK_LINK_HPP
#define HIDEANDLINK_LIB_LINK_LINK_HPP

#include <Arduino.h>
#include <esp_now.h>
#include <WiFi.h>


#define HEARTBEAT_INTERVAL 1000

enum class LinkMessageType {
  HEARTBEAT = 0,
  COMMAND = 1
};

enum class HLState {
  INIT = 0,
  HIDE = 1,
  SEEK = 2,
  TIMEOUT = 3
};

class Link {
private:
  uint64_t lastHeartbeatTime = 0;
  HLState state = HLState::INIT;
  uint8_t linkScore = 0;

  void receive(const esp_now_recv_info_t* info, const uint8_t* data, int len);
  friend void onDataReceived(const esp_now_recv_info_t* info, const uint8_t* data, int len);
  bool send(const uint8_t* peer_addr, String data, LinkMessageType type);
  bool broadcast(String data, LinkMessageType type);
  void heartbeat();
  uint8_t mapRssiToScore(int8_t rssi) const;

public:
  Link();
  ~Link();

  void setup();
  void run();
  uint8_t getLinkScore() const;
};

#endif // HIDEANDLINK_LIB_LINK_LINK_HPP
