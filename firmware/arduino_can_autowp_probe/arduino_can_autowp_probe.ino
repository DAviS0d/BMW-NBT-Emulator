/* Independent driver and bitrate comparison, internal loopback only. */
#include <SPI.h>
#include <mcp2515.h>
MCP2515 can(10,1000000);
void writeReg(byte address,byte value) {
  SPI.beginTransaction(SPISettings(1000000,MSBFIRST,SPI_MODE0));digitalWrite(10,LOW);
  SPI.transfer(2);SPI.transfer(address);SPI.transfer(value);digitalWrite(10,HIGH);SPI.endTransaction();
}
void setup() {
  Serial.begin(115200);pinMode(4,OUTPUT);digitalWrite(4,HIGH);pinMode(9,OUTPUT);digitalWrite(9,HIGH);SPI.begin();
  const CAN_SPEED speeds[]={CAN_500KBPS,CAN_250KBPS,CAN_125KBPS,CAN_1000KBPS};
  const unsigned rates[]={500,250,125,1000};
  for(byte rate=0;rate<4;++rate) {
    can.reset();
    if(can.setBitrate(speeds[rate],MCP_16MHZ)!=MCP2515::ERROR_OK) {
      Serial.println("INIT_FAIL");continue;
    }
    // Route all valid traffic to RXB1. RXB0 requires extended frames while its
    // MIDE-masked filters require standard frames, so no frame can match RXB0.
    can.setFilterMask(MCP2515::MASK0,true,0x1FFFFFFF);
    can.setFilter(MCP2515::RXF0,false,0x7FF);
    can.setFilter(MCP2515::RXF1,false,0x7FF);
    writeReg(0x60,0x40);writeReg(0x70,0);
    if(can.setLoopbackMode()!=MCP2515::ERROR_OK){Serial.println("MODE_FAIL");continue;}
    unsigned failures=0;
    for(byte sequence=0;sequence<32;++sequence) {
      struct can_frame tx={0},rx={0};tx.can_id=0x321;tx.can_dlc=8;
      for(byte i=0;i<8;++i)tx.data[i]=sequence^(i*37);
      bool sent=can.sendMessage(MCP2515::TXB0,&tx)==MCP2515::ERROR_OK;
      delay(3);
      bool got=can.readMessage(&rx)==MCP2515::ERROR_OK;
      if(!sent || !got || tx.can_id!=rx.can_id || rx.can_dlc!=8 || memcmp(tx.data,rx.data,8)) {
        ++failures;
        if(failures<4) {
          Serial.print("MISMATCH SEQ=");Serial.print(sequence);Serial.print(" RX=");Serial.print(rx.data[0]);
          Serial.print(" SENT=");Serial.print(sent);Serial.print(" GOT=");Serial.println(got);
        }
      }
    }
    Serial.print("AUTOWP_KBIT=");Serial.print(rates[rate]);Serial.print(" FAILURES=");Serial.println(failures);
  }
  can.reset();Serial.println("AUTOWP_PROBE_DONE_CLOSED");
}
void loop() {}
