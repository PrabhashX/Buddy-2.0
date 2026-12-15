#pragma once
// Host-only Arduino surface for testing the actual sketch. Never include this folder in an ESP32 build.
#include <cstdint>
#include <cstdarg>
#include <cstdio>
#include <cstring>
#include <deque>
#include <string>
#define IRAM_ATTR
constexpr int HIGH=1, LOW=0, OUTPUT=1, INPUT=0, INPUT_PULLUP=2, CHANGE=3;
using portMUX_TYPE=int;
constexpr int portMUX_INITIALIZER_UNLOCKED=0;
extern uint32_t fakeUs;
extern int pins[64],duty[64];
inline void portENTER_CRITICAL_ISR(int*) {}
inline void portEXIT_CRITICAL_ISR(int*) {}
inline void portENTER_CRITICAL(int*) {}
inline void portEXIT_CRITICAL(int*) {}
inline uint32_t micros(){return fakeUs;}
inline uint32_t millis(){return fakeUs/1000;}
inline void delayMicroseconds(unsigned n){fakeUs+=n;}
inline int digitalRead(int p){return pins[p];}
inline void digitalWrite(int p,int v){pins[p]=v;}
inline void pinMode(int,int){}
inline int digitalPinToInterrupt(int n){return n;}
inline void attachInterrupt(int,void(*)(),int){}
inline bool ledcAttach(int,int,int){return true;}
inline bool ledcWrite(int p,int v){duty[p]=v;return true;}
struct TestSerial {
  std::deque<char> input;
  std::string output;
  void begin(int){}
  int available(){return static_cast<int>(input.size());}
  int read(){int c=input.front(); input.pop_front(); return c;}
  int availableForWrite(){return 128;}
  void printf(const char* format,...){
    char buf[160]; va_list args; va_start(args,format);
    vsnprintf(buf,sizeof(buf),format,args); va_end(args); output+=buf;
  }
  void feed(const std::string &s){for(char c:s)input.push_back(c);input.push_back('\n');}
};
extern TestSerial Serial;
