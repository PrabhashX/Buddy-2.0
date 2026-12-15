#pragma once
#include <stdint.h>

// Shared by the ESP32 sketch and native firmware tests. Times are MCU milliseconds.
struct Guard {
  explicit Guard(uint16_t threshold = 30) : limit(threshold) {}
  const uint16_t limit;
  uint32_t session = 0, ticket = 0, issued = 0, lastHeartbeat = 0;
  uint32_t lastSeq = 0, rangeAt = 0, pulseAt = 0;
  int range = -1;
  bool acknowledged = false, used = true, haveHeartbeat = false;
  bool armed = false, active = false;
  const char *reason = "boot";

  void disable(const char *why) {
    armed = active = false;
    used = true;
    reason = why;
  }
  void newSession(uint32_t id) {
    disable("new_session");
    session = id;
    lastSeq = ticket = 0;
    acknowledged = haveHeartbeat = false;
  }
  void issue(uint32_t now) {
    if (++ticket == 0) ++ticket;
    issued = now;
    acknowledged = false;
    used = false;
  }
  bool heartbeat(uint32_t id, uint32_t challenge, uint32_t now) {
    if (!session || id != session || !ticket || challenge != ticket || acknowledged || now-issued > 150)
      return false;
    acknowledged = haveHeartbeat = true;
    lastHeartbeat = now;
    return true;
  }
  void sample(int cm,uint32_t now) {
    range = cm;
    rangeAt = now;
  }
  const char *fault(uint32_t now,bool estop) const {
    if (estop) return "estop";
    if (!session || !haveHeartbeat || now-lastHeartbeat > 300) return "heartbeat";
    if (range < 0) return "no_echo";
    if (now-rangeAt > 150) return "stale_echo";
    if (range <= limit) return "obstacle";
    return nullptr;
  }
  bool rearm(uint32_t now,bool estop) {
    const char *why=fault(now,estop);
    if (why) { disable(why); return false; }
    armed = true;
    reason = "armed";
    return true;
  }
  bool pulse(uint32_t id,uint32_t seq,uint32_t token,uint32_t now,bool estop) {
    const char *why=fault(now,estop);
    if (why) { disable(why); return false; }
    if (!armed || active || id!=session || !seq || seq<=lastSeq ||
        !acknowledged || used || token!=ticket || now-issued>150) return false;
    lastSeq=seq;
    used=active=true;
    pulseAt=now;
    reason="pulse";
    return true;
  }
  void tick(uint32_t now,bool estop) {
    const char *why=fault(now,estop);
    if (estop || ((armed || active) && why)) {
      disable(why);
    } else if (active && now-pulseAt >= 200) {
      active=false;
      reason="pulse_done";
    }
  }
};
