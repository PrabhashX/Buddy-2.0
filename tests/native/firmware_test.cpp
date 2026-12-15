#include "Arduino.h"
#include <cstdlib>
#include <iostream>
#include "../../firmware/buddy_guard/buddy_guard.ino"
uint32_t fakeUs=0;
int pins[64]={},duty[64]={};
TestSerial Serial;
int checked=0;
void check(bool condition,const char *name){
  if (!condition) {std::cerr<<"FAIL "<<name<<"\n";std::exit(1);}
  ++checked;
}
Guard ready(uint32_t t){
  Guard g;
  g.newSession(9);g.sample(50,t);g.issue(t);
  check(g.heartbeat(9,g.ticket,t),"fresh heartbeat");
  check(g.rearm(t,false),"fresh physical arm");
  return g;
}
void at(uint32_t ms){fakeUs=ms*1000;loop();}
void wire(const std::string &line){Serial.feed(line);loop();}
int main(){
  Guard cold; check(!cold.rearm(0,false),"boot disarmed");
  Guard g=ready(500);check(!g.pulse(9,1,0,500,false),"unknown ticket");
  check(g.pulse(9,1,g.ticket,500,false),"clear pulse");check(g.active,"active pin request");
  g.sample(50,650);g.tick(699,false);check(g.active,"before pulse limit");
  g.tick(700,false);check(!g.active,"200 ms local expiry");
  g.issue(700);g.heartbeat(9,g.ticket,700);check(!g.pulse(9,1,g.ticket,701,false),"duplicate sequence");
  g.disable("stop");check(!g.pulse(9,2,g.ticket,701,false),"stop blocks re-entry");
  for(int cm: {-1,10,30}) {Guard q=ready(100);q.sample(cm,101);check(!q.pulse(9,1,q.ticket,101,false),"blocked range");}
  Guard stale=ready(0);check(!stale.pulse(9,1,stale.ticket,151,false),"stale range");
  Guard dead=ready(200);dead.sample(70,505);dead.tick(501,false);check(!dead.armed,"heartbeat timeout");
  Guard delayed=ready(1000);delayed.sample(50,1151);check(!delayed.pulse(9,1,delayed.ticket,1151,false),"expired permit");
  Guard reset=ready(10);reset.newSession(88);check(!reset.armed&&!reset.haveHeartbeat,"new session disarms");
  Guard pause=ready(100);pause.pulse(9,1,pause.ticket,100,false);pause.tick(101,true);
  check(!pause.active&&!pause.armed,"hardware stop dominates");
  Guard wrap=ready(0xfffffff0U);check(wrap.pulse(9,1,wrap.ticket,5,false),"millisecond rollover");
  pins[STOP_SENSE]=LOW;pins[ARM_KEY]=HIGH;setup();
  check(pins[STBY]==LOW,"actual sketch boots standby low");
  at(61); pins[ECHO]=HIGH;fakeUs=62000;echoChange();pins[ECHO]=LOW;fakeUs=64900;echoChange();loop();
  check(guard.range==50,"actual pulse echo converts to 50 cm");
  wire("N 71");at(98);check(Serial.output.find("Q 71 1")!=std::string::npos,"actual firmware issues challenge");
  wire("H 71 1");check(guard.haveHeartbeat,"actual line parser accepts correct heartbeat");
  pins[ARM_KEY]=LOW;at(99);at(125);check(guard.armed,"hardware button debounced");
  pins[TURN_HOLD]=LOW;wire("P 71 1 1");check(driveOn&&pins[STBY]==HIGH&&duty[APWM]>0,"guard enables real sketch output pins in mock HAL");
  pins[STOP_SENSE]=HIGH;at(126);check(!driveOn&&pins[STBY]==LOW&&duty[BPWM]==0,"open NC contact cuts both PWM outputs");
  pins[STOP_SENSE]=LOW;at(128);check(!guard.armed,"release cannot auto-rearm");
  wire("P 71 2 1");check(!driveOn,"old command stays blocked");
  at(160);check(guard.range==-1,"missing echo becomes invalid");
  for (char turn : {'L','R'}) {
    guard.newSession(71); guard.issue(160); guard.sample(80,160);
    guard.heartbeat(71,guard.ticket,160); guard.rearm(160,false);
    pins[TURN_HOLD]=LOW;
    std::string line=std::string(1,turn)+" 71 1 1";
    std::strcpy(rx,line.c_str());
    parseLine(160,false);
    check(driveOn && pins[A1PIN]!=(pins[B1PIN]),"opposite wheel directions for pivot");
    check(pins[A1PIN]==(turn=='R'?HIGH:LOW),"correct pivot side");
    pins[TURN_HOLD]=HIGH;applyDrive();
    check(!driveOn && !guard.armed && pins[STBY]==LOW,"hold release cuts pivot");
  }
  guard.newSession(71);guard.issue(165);guard.sample(80,165);
  guard.heartbeat(71,1,165);guard.rearm(165,false);
  std::strcpy(rx,"R 71 1 1");parseLine(165,false);
  check(!driveOn && !guard.armed,"unheld pivot rejected before power");
  guard.newSession(71);guard.issue(170);guard.sample(80,170);
  guard.heartbeat(71,1,170);guard.rearm(170,false);
  std::strcpy(rx,"P 71 1 1");parseLine(170,false);
  check(!driveOn && !guard.armed,"unheld forward pulse rejected");
  std::cout<<checked<<" native firmware checks passed (mock pins, actual sketch).\n";
}
