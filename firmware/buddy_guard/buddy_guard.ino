// Classic ESP32-WROOM-32 DevKitC; Arduino-ESP32 core 3.x. Independent physical NC motor cut required.
#include <Arduino.h>
#include <stdio.h>
#include <initializer_list>
#include "guard.h"

constexpr int A1PIN=25,A2PIN=26,APWM=27,B1PIN=16,B2PIN=17,BPWM=14,STBY=33;
constexpr int TRIG=18,ECHO=19,STOP_SENSE=32,ARM_KEY=21,TURN_HOLD=22;
constexpr int FORWARD_DUTY=58;  // Initial bench setting. Measure actual chassis speed.
constexpr uint16_t MIN_CLEAR_CM=30;
Guard guard(MIN_CLEAR_CM);
portMUX_TYPE echoLock=portMUX_INITIALIZER_UNLOCKED;
volatile uint32_t riseUs=0,widthUs=0;
volatile bool sawRise=false,waitingEcho=false,echoReady=false;
uint32_t triggerUs=0,issueAt=0,statusAt=0,armChanged=0;
bool armRaw=false,armStable=false,driveOn=false,pwmReady=false;
char rx[72];
size_t rxLength=0;
bool discardLine=false;
char driveKind='P';

void IRAM_ATTR echoChange() {
  uint32_t at=micros();
  bool high=digitalRead(ECHO)==HIGH;
  portENTER_CRITICAL_ISR(&echoLock);
  if (waitingEcho && high) { riseUs=at; sawRise=true; }
  else if (waitingEcho && sawRise) {
    widthUs=at-riseUs; echoReady=true; waitingEcho=false; sawRise=false;
  }
  portEXIT_CRITICAL_ISR(&echoLock);
}
void checkSonar(uint32_t ms) {
  uint32_t us=micros(), width=0;
  bool expired=false,ready=false;
  portENTER_CRITICAL(&echoLock);
  if (echoReady) { width=widthUs; ready=true; echoReady=false; }
  if (waitingEcho && us-triggerUs>26000) { waitingEcho=false; sawRise=false; expired=true; }
  portEXIT_CRITICAL(&echoLock);
  if (ready) {
    int cm=(int)(width/58);
    guard.sample(width>=100 && width<=24000 ? cm : -1,ms);
  } else if (expired) guard.sample(-1,ms);
  if (us-triggerUs>=60000) {
    triggerUs=us;
    portENTER_CRITICAL(&echoLock);
    sawRise=false; waitingEcho=true;
    portEXIT_CRITICAL(&echoLock);
    digitalWrite(TRIG,HIGH); delayMicroseconds(10); digitalWrite(TRIG,LOW);
  }
}
void applyDrive() {
  if (guard.active && digitalRead(TURN_HOLD)!=LOW) guard.disable("hold_released");
  bool allow=pwmReady && guard.active && digitalRead(STOP_SENSE)==LOW;
  if (allow==driveOn) return;
  if (!allow) {
    digitalWrite(STBY,LOW); ledcWrite(APWM,0); ledcWrite(BPWM,0);
  } else {
    bool leftForward=driveKind!='L', rightForward=driveKind!='R';
    digitalWrite(A1PIN,leftForward?HIGH:LOW); digitalWrite(A2PIN,leftForward?LOW:HIGH);
    digitalWrite(B1PIN,rightForward?HIGH:LOW); digitalWrite(B2PIN,rightForward?LOW:HIGH);
    ledcWrite(APWM,FORWARD_DUTY); ledcWrite(BPWM,FORWARD_DUTY); digitalWrite(STBY,HIGH);
  }
  driveOn=allow;
}
void parseLine(uint32_t now,bool stop) {
  unsigned long id=0,seq=0,ticket=0;
  char extra;
  if (strcmp(rx,"S")==0) { guard.disable("stop"); applyDrive(); return; }
  if (sscanf(rx,"N %lu %c",&id,&extra)==1 && id!=0) { guard.newSession(id); applyDrive(); return; }
  if (sscanf(rx,"H %lu %lu %c",&id,&ticket,&extra)==2) { guard.heartbeat(id,ticket,now); return; }
  char kind=0;
  if (sscanf(rx,"%c %lu %lu %lu %c",&kind,&id,&seq,&ticket,&extra)==4 &&
      (kind=='P' || kind=='L' || kind=='R')) {
    if (digitalRead(TURN_HOLD)!=LOW) { guard.disable("enable_not_held"); applyDrive(); return; }
    if (guard.pulse(id,seq,ticket,now,stop)) driveKind=kind;
    applyDrive();
  }
}
void setup() {
  pinMode(STBY,OUTPUT); digitalWrite(STBY,LOW);
  for (int p : {A1PIN,A2PIN,B1PIN,B2PIN,TRIG}) { pinMode(p,OUTPUT); digitalWrite(p,LOW); }
  pinMode(ECHO,INPUT); pinMode(STOP_SENSE,INPUT_PULLUP); pinMode(ARM_KEY,INPUT_PULLUP);
  pinMode(TURN_HOLD,INPUT_PULLUP);
  armRaw=armStable=digitalRead(ARM_KEY)==LOW; // Held at startup never counts as a new press.
  bool left=ledcAttach(APWM,1000,8);
  bool right=ledcAttach(BPWM,1000,8);
  pwmReady=left && right;
  if (left) ledcWrite(APWM,0);
  if (right) ledcWrite(BPWM,0);
  attachInterrupt(digitalPinToInterrupt(ECHO),echoChange,CHANGE);
  Serial.begin(115200);
}
void loop() {
  uint32_t now=millis();
  bool estop=digitalRead(STOP_SENSE)!=LOW;
  checkSonar(now);
  guard.tick(now,estop); applyDrive();
  bool key=digitalRead(ARM_KEY)==LOW;
  if (key!=armRaw) { armRaw=key; armChanged=now; }
  if (key!=armStable && now-armChanged>=25) {
    armStable=key;
    if (key && pwmReady) guard.rearm(now,estop);
  }
  for (int budget=0; budget<48 && Serial.available(); ++budget) {
    char c=(char)Serial.read();
    if (c=='\r') continue;
    if (c=='\n') {
      if (!discardLine) { rx[rxLength]='\0'; parseLine(now,estop); }
      rxLength=0; discardLine=false;
    } else if (rxLength<sizeof(rx)-1 && !discardLine) rx[rxLength++]=c;
    else discardLine=true;
  }
  if (guard.session && now-issueAt>=90 && Serial.availableForWrite()>=48) {
    issueAt=now; guard.issue(now);
    Serial.printf("Q %lu %lu\n",(unsigned long)guard.session,(unsigned long)guard.ticket);
  }
  if (guard.session && now-statusAt>=100 && Serial.availableForWrite()>=56) {
    statusAt=now;
    Serial.printf("T %lu %d %d %d %s\n",(unsigned long)guard.session,guard.armed,driveOn,
                  guard.range,pwmReady?guard.reason:"pwm_error");
  }
}
