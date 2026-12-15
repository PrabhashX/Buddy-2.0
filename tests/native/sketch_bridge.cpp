// Test-only pipe transport. The robot sketch below runs unchanged with mock pins and time.
#include "Arduino.h"
#include <iostream>
#include <sstream>
#include "../../firmware/buddy_guard/buddy_guard.ino"

uint32_t fakeUs = 0;
int pins[64] = {}, duty[64] = {};
TestSerial Serial;

int main() {
  pins[STOP_SENSE] = LOW;
  pins[ARM_KEY] = HIGH;
  pins[TURN_HOLD] = HIGH;
  setup();
  std::string line;
  unsigned previousMs = 0;
  while (std::getline(std::cin, line)) {
    std::istringstream command(line);
    std::string op;
    command >> op;
    if (op == "QUIT") {
      return 0;
    } else if (op == "AT") {
      unsigned targetMs;
      int cm, pressed, stop;
      if (!(command >> targetMs >> cm >> pressed >> stop) || targetMs < previousMs) return 2;
      pins[ARM_KEY] = pressed ? LOW : HIGH;
      pins[STOP_SENSE] = stop ? HIGH : LOW;
      for (unsigned ms = previousMs + 1; ms <= targetMs; ++ms) {
        uint32_t nowUs = ms * 1000;
        if (cm > 0 && waitingEcho && nowUs >= triggerUs + 80 + 58u * cm) {
          fakeUs = triggerUs + 80;
          pins[ECHO] = HIGH;
          echoChange();
          fakeUs += 58u * cm;
          pins[ECHO] = LOW;
          echoChange();
        }
        fakeUs = nowUs;
        loop();
      }
      previousMs = targetMs;
    } else if (op == "HOLD") {
      int held;
      if (!(command >> held)) return 2;
      pins[TURN_HOLD] = held ? LOW : HIGH;
      loop();
    } else if (op == "WIRE") {
      Serial.feed(line.substr(5));
      loop();
    } else {
      return 2;
    }
    std::cout << Serial.output;
    Serial.output.clear();
    std::cout << "END " << driveOn << " " << guard.armed << "\n" << std::flush;
  }
}
