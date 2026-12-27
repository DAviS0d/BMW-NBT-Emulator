/* USB SLCAN bridge for Uno + MCP2515, 16 MHz, CS 10.
 * Starts CLOSED (MCP configuration mode). `l` is internal loopback; `L` is listen-only.
 * `O` explicitly enables normal physical CAN. Serial: 115200 baud, CR lines.
 */
#include <SPI.h>
#include <mcp_can.h>

MCP_CAN controller(10);
char line[48]; uint8_t used=0; bool overflowed=false, healthy=false;
char mode='C'; uint8_t speed=CAN_500KBPS;

byte registerRead(byte address) {
  SPI.beginTransaction(SPISettings(1000000,MSBFIRST,SPI_MODE0));
  digitalWrite(10,LOW); SPI.transfer(3); SPI.transfer(address); byte value=SPI.transfer(0);
  digitalWrite(10,HIGH); SPI.endTransaction(); return value;
}
void registerWrite(byte address,byte value) {
  SPI.beginTransaction(SPISettings(1000000,MSBFIRST,SPI_MODE0));
  digitalWrite(10,LOW);SPI.transfer(2);SPI.transfer(address);SPI.transfer(value);
  digitalWrite(10,HIGH);SPI.endTransaction();
}
bool transmitFrame(unsigned long id, byte len, const byte *data, bool extended, bool remote) {
  if(registerRead(0x30)&8)return false;
  byte raw[13]={0};
  if(extended) {
    raw[0]=id>>21; raw[1]=((id>>13)&0xE0)|8|((id>>16)&3);
    raw[2]=id>>8;raw[3]=id;
  } else {raw[0]=id>>3;raw[1]=id<<5;}
  raw[4]=len|(remote?0x40:0);
  for(byte i=0;i<len;++i)raw[5+i]=data[i];
  SPI.beginTransaction(SPISettings(1000000,MSBFIRST,SPI_MODE0));
  digitalWrite(10,LOW);SPI.transfer(0x40);
  for(byte i=0;i<13;++i)SPI.transfer(raw[i]);
  digitalWrite(10,HIGH);
  delayMicroseconds(5);
  // Dedicated RTS in SPI mode 0 avoids the TXREQ byte-write erratum.
  digitalWrite(10,LOW);SPI.transfer(0x81);digitalWrite(10,HIGH);
  SPI.endTransaction();
  unsigned long started=micros();
  while(registerRead(0x30)&8)if(micros()-started>5000)return false;
  return true;
}

int hexDigit(char c) {
  if (c>='0' && c<='9') return c-'0';
  if (c>='a' && c<='f') return c-'a'+10;
  if (c>='A' && c<='F') return c-'A'+10;
  return -1;
}
void hexPrint(unsigned long n, uint8_t width) {
  const char *digits="0123456789ABCDEF";
  while (width) { --width; Serial.write(digits[(n>>(width*4))&15]); }
}
bool initialize() {
  healthy=controller.begin(MCP_STDEXT,speed,MCP_16MHZ)==CAN_OK;
  // Keep RXB0 reserved/full and use its documented BUKT rollover into RXB1.
  // A zero mask accepts every valid identifier. Never read/clear RXB0: this
  // shield returns stale RXB0 contents. Effective hardware queue depth is one.
  if(healthy)healthy=controller.init_Mask(0,0,0)==CAN_OK;
  if(healthy)healthy=controller.init_Mask(1,0,0)==CAN_OK;
  if (healthy) healthy=controller.setMode(MODE_CONFIG)==CAN_OK;
  if(healthy) {
    registerWrite(0x60,0x04);registerWrite(0x70,0);
    registerWrite(0x2B,0x02); // interrupt only for RXB1
    registerWrite(0x2C,0x01); // RXB0 locked; incoming traffic rolls over to RXB1
    healthy=(registerRead(0x60)&0xE4)==0x04 && (registerRead(0x2C)&3)==1;
  }
  mode='C'; return healthy;
}
void receiveFrame() {
  // Read only RXB1. READ RX BUFFER clears RX1IF when CS rises; RX0IF stays set.
  byte raw[13];
  SPI.beginTransaction(SPISettings(1000000,MSBFIRST,SPI_MODE0));
  digitalWrite(10,LOW); SPI.transfer(0x94);
  for (byte i=0;i<13;++i)raw[i]=SPI.transfer(0);
  digitalWrite(10,HIGH); SPI.endTransaction();
  bool extended=raw[1]&8;
  bool remote=extended?(raw[4]&0x40):(raw[1]&0x10);
  unsigned long id=((unsigned long)raw[0]<<3)|(raw[1]>>5);
  if(extended)id=(id<<18)|((unsigned long)(raw[1]&3)<<16)|((unsigned long)raw[2]<<8)|raw[3];
  byte len=raw[4]&15; if(len>8)return;
  Serial.write(extended ? (remote?'R':'T') : (remote?'r':'t'));
  hexPrint(id&0x1FFFFFFFUL,extended?8:3); hexPrint(len,1);
  if (!remote) for (uint8_t i=0;i<len;++i) hexPrint(raw[i+5],2);
  Serial.write('\r');
}
bool processLine() {
  char cmd=line[0];
  if(used==1 && cmd=='D') {
    Serial.print(F("D STAT="));hexPrint(registerRead(0x0E),2);
    Serial.print(F(" CTRL="));hexPrint(registerRead(0x0F),2);
    Serial.print(F(" INTF="));hexPrint(registerRead(0x2C),2);
    Serial.print(F(" TX0="));for(byte i=0;i<14;++i)hexPrint(registerRead(0x30+i),2);
    Serial.print(F(" RX0="));for(byte i=0;i<14;++i)hexPrint(registerRead(0x60+i),2);
    Serial.print(F(" RX1="));for(byte i=0;i<14;++i)hexPrint(registerRead(0x70+i),2);
    return true;
  }
  if (used==1 && cmd=='V') { Serial.print(F("V0100")); return true; }
  if (used==1 && cmd=='N') { Serial.print(F("N0010")); return true; }
  if (used==1 && cmd=='X') {
    Serial.print(F("X MCP=")); Serial.print(healthy?F("OK"):F("FAIL"));
    Serial.print(F(" OSC=16 CS=10 RX=B1 MODE=")); Serial.write(mode);
    if (healthy) { Serial.print(F(" ERR=")); hexPrint(controller.getError(),2); }
    return true;
  }
  if (used==1 && cmd=='F') { Serial.write('F'); hexPrint(healthy?controller.getError():255,2); return true; }
  if (used==1 && cmd=='C') {
    if (!healthy || controller.setMode(MODE_CONFIG)!=CAN_OK) return false;
    registerWrite(0x2C,0x01); // discard pending RXB1 data while preserving RXB0 reservation
    mode='C'; return true;
  }
  if (used==2 && cmd=='S' && mode=='C') {
    switch(line[1]) {
      case '0':speed=CAN_10KBPS;break; case '1':speed=CAN_20KBPS;break;
      case '2':speed=CAN_50KBPS;break; case '3':speed=CAN_100KBPS;break;
      case '4':speed=CAN_125KBPS;break; case '5':speed=CAN_250KBPS;break;
      case '6':speed=CAN_500KBPS;break; case '8':speed=CAN_1000KBPS;break;
      default:return false;
    }
    return initialize();
  }
  if (used==2 && cmd=='Z' && line[1]=='0') return true;
  if (used==1 && (cmd=='O' || cmd=='L' || cmd=='l') && mode=='C' && healthy) {
    byte requested=cmd=='O'?MCP_NORMAL:cmd=='L'?MCP_LISTENONLY:MCP_LOOPBACK;
    if (controller.setMode(requested)!=CAN_OK) return false;
    mode=cmd; return true;
  }
  if ((cmd=='t'||cmd=='T'||cmd=='r'||cmd=='R') && (mode=='O'||mode=='l') && healthy) {
    bool ext=cmd=='T'||cmd=='R', remote=cmd=='r'||cmd=='R';
    uint8_t digits=ext?8:3; if (used<digits+2) return false;
    unsigned long id=0;
    for (uint8_t i=1;i<=digits;++i) { int h=hexDigit(line[i]); if(h<0)return false; id=(id<<4)|h; }
    int len=hexDigit(line[digits+1]);
    if (len<0||len>8||id>(ext?0x1FFFFFFFUL:0x7FFUL)||used!=digits+2+(remote?0:len*2)) return false;
    byte data[8]={0};
    if (!remote) for(uint8_t i=0;i<len;++i) {
      int h=hexDigit(line[digits+2+i*2]),lo=hexDigit(line[digits+3+i*2]);
      if(h<0||lo<0)return false; data[i]=(h<<4)|lo;
    }
    bool sent=transmitFrame(id,len,data,ext,remote);
    if(mode=='l')delayMicroseconds(1000);
    return sent;
  }
  return false;
}
void setup() { Serial.begin(115200); pinMode(4,OUTPUT);digitalWrite(4,HIGH); SPI.begin(); initialize(); }
void loop() {
  while(Serial.available()) {
    char c=Serial.read();
    if(c=='\n')continue;
    if(c=='\r') {
      bool ok=!overflowed && used && processLine(); Serial.write(ok?'\r':'\a');
      used=0; overflowed=false;
    } else if(used<sizeof(line)-1 && !overflowed)line[used++]=c;
    else overflowed=true;
  }
  if(healthy && mode!='C' && (registerRead(0x2C)&2))receiveFrame();
}
