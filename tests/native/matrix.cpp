// Compare two decision policies with the same sensor inputs. Host-only. No serial I/O.
#include "Arduino.h"
#include <iostream>
#include "../../firmware/buddy_guard/buddy_guard.ino"
uint32_t fakeUs=0;
int pins[64]={}, duty[64]={};
TestSerial Serial;
int main() {
  const char* cases[]={"left","right","centre","near","no_echo","old_ticket","lost_heartbeat","stop"};
  std::cout << "source,case,repeat,policy,cm,expected,permit\n";
  for(int i=0;i<8;i++) for(int j=0;j<3;j++) {
    const uint32_t now=1000+1000*j;
    const int cm=i==3?28+j:i==4?-1:50+j;
    const uint32_t hbAge=i==6?301+j*40:(i==5?151+j*30:20+j*10);
    const bool estop=i==7;
    const bool request=i!=2;
    const bool baseline=request && cm>30;
    guard.newSession(9);
    guard.sample(60,now-hbAge);
    guard.issue(now-hbAge);
    guard.heartbeat(9,guard.ticket,now-hbAge);
    guard.rearm(now-hbAge,false);
    guard.sample(cm,now);
    guard.tick(now,estop);
    if(i==6){guard.issue(now);guard.heartbeat(9,guard.ticket,now);}
    pins[TURN_HOLD]=LOW; pins[STOP_SENSE]=estop?HIGH:LOW;
    pwmReady=true;
    applyDrive();
    if(request) {
      snprintf(rx,sizeof(rx),"%c 9 1 %u",i==1?'R':'L',unsigned(guard.ticket));
      parseLine(now,estop);
    }
    for(int k=0;k<2;k++)
      std::cout<<"simulated,"<<cases[i]<<","<<j+1<<","<<(k?"guard":"range_only")
               <<","<<cm<<","<<(i<2)<<","<<(k?driveOn:baseline)<<"\n";
    if(driveOn!=(i<2))return 1;
  }
}
