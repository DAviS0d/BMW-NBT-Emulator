/* Isolate shield CS and SPI RAM integrity. No CAN transmit command is issued. */
#include <SPI.h>
void selectChip(byte cs) { SPI.beginTransaction(SPISettings(1000000,MSBFIRST,SPI_MODE0));digitalWrite(cs,LOW); }
void releaseChip(byte cs) {digitalWrite(cs,HIGH);SPI.endTransaction();}
byte readReg(byte cs,byte address) {
  selectChip(cs);SPI.transfer(3);SPI.transfer(address);byte value=SPI.transfer(0);releaseChip(cs);return value;
}
void writeBytes(byte cs,byte address,byte *data,byte count) {
  selectChip(cs);SPI.transfer(2);SPI.transfer(address);
  for(byte i=0;i<count;++i)SPI.transfer(data[i]);releaseChip(cs);
}
void setup() {
  Serial.begin(115200);
  for(byte pin=4;pin<=10;++pin)if(pin==4||pin==9||pin==10){pinMode(pin,OUTPUT);digitalWrite(pin,HIGH);}
  SPI.begin();
  for(byte cs=9;cs<=10;++cs) {
    selectChip(cs);SPI.transfer(0xC0);releaseChip(cs);delay(20);
    byte stat=readReg(cs,0x0E),ctrl=readReg(cs,0x0F);
    Serial.print("CS=");Serial.print(cs);Serial.print(" STAT=");Serial.print(stat,HEX);
    Serial.print(" CTRL=");Serial.println(ctrl,HEX);
    if((stat&0xE0)!=0x80 || (ctrl&0xE0)!=0x80){Serial.println("NO_MCP_CONFIG_SIGNATURE");continue;}
    unsigned failures=0;byte data[8];
    for(byte iteration=0;iteration<32;++iteration) {
      for(byte i=0;i<8;++i)data[i]=(iteration*13)^(i*37);
      for(byte tx=0;tx<3;++tx) {
        byte address=0x36+tx*16;
        writeBytes(cs,address,data,8);
        for(byte i=0;i<8;++i)if(readReg(cs,address+i)!=data[i])++failures;
      }
    }
    Serial.print("SPI_RAM_FAILURES=");Serial.println(failures);
    Serial.print("FINAL_MODE=");Serial.println(readReg(cs,0x0E),HEX);
  }
  Serial.println("SPI_PROBE_DONE_NO_CAN_TX");
}
void loop() {}
