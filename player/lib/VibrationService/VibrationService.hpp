#ifndef VIBRATION_SERVICE_HPP
#define VIBRATION_SERVICE_HPP

#include <Arduino.h>

class VibrationService {
public:
    VibrationService();
    void begin();
    void update();
};

#endif // VIBRATION_SERVICE_HPP
