#ifndef LINK_SERVICE_HPP
#define LINK_SERVICE_HPP

#include <Arduino.h>

#include <ArduinoJson.h>
#include <esp_now.h>
#include <WiFi.h>

class LinkService {
private:
  uint8_t BCAST[6] = {0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF};

public:
  LinkService();
  void begin();

  void send(const uint8_t * mac, const uint8_t *data, int len);
};

#endif // LINK_SERVICE_HPP
