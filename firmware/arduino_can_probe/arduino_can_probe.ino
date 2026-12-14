// Isolated controller diagnostic: internal loopback only; no physical CAN TX.
#include <SPI.h>
#include <mcp_can.h>
MCP_CAN can(10);
byte reg(byte a) {
  SPI.beginTransaction(SPISettings(1000000,MSBFIRST,SPI_MODE0));
  digitalWrite(10,LOW);SPI.transfer(3);SPI.transfer(a);byte r=SPI.transfer(0);
  digitalWrite(10,HIGH);SPI.endTransaction();return r;
}
void setup() {
  Serial.begin(115200);
  pinMode(4,OUTPUT); digitalWrite(4,HIGH); // deselect shield SD slot
  if(can.begin(MCP_ANY,CAN_500KBPS,MCP_16MHZ)!=CAN_OK) {Serial.println("INIT_FAIL");return;}
  can.setMode(MCP_LOOPBACK);
  delay(200);
  for(byte sequence=0;sequence<10;++sequence) {
    byte data[2]={sequence,(byte)(sequence^0xA5)};
    byte sent=can.sendMsgBuf(0x321,0,2,data);
    delay(10);
    Serial.print("TX="); Serial.print(sequence);Serial.print(" RESULT=");Serial.print(sent);
    Serial.print(" INTF=");Serial.print(reg(0x2C),HEX);
    Serial.print(" RX0=");Serial.print(reg(0x66));Serial.print(',');Serial.print(reg(0x67));
    Serial.print(" RX1=");Serial.print(reg(0x76));Serial.print(',');Serial.print(reg(0x77));
    if(can.checkReceive()==CAN_MSGAVAIL) {
      unsigned long id=0;byte length=0;byte received[8]={0};
      can.readMsgBuf(&id,&length,received);
      Serial.print(" RX_ID=");Serial.print(id,HEX);Serial.print(" LEN=");Serial.print(length);
      Serial.print(" DATA=");Serial.print(received[0]);Serial.print(',');Serial.print(received[1]);
    } else Serial.print(" NO_RX");
    Serial.println();delay(100);
  }
  can.setMode(MODE_CONFIG);
  Serial.println("PROBE_DONE_CLOSED");
}
void loop() {}
