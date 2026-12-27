/* © 2026 davisod & JEtsKi
 * Verify Linux DMA write boundaries and uint32 cursor/ring wrap independently
 * of GL, QEMU and proprietary firmware. */
#include "glh.h"
#include <assert.h>
#include <stdlib.h>
#include <stdio.h>

static void cursor(uint8_t *region, uint32_t offset, uint32_t value) {
    memcpy(region+offset,&value,4); value=~value; memcpy(region+offset+4,&value,4);
}
int main(void) {
    uint8_t *region=calloc(1,DMA_REGION_BYTES); assert(region);
    uint32_t start=0xfffffff8u;
    cursor(region,DMA_OFF_TX_HEAD,16);
    cursor(region,DMA_OFF_TX_TAIL,start);
    cursor(region,DMA_OFF_RX_HEAD,start);
    cursor(region,DMA_OFF_RX_TAIL,start);
    uint8_t expected[24],actual[24];
    for(unsigned i=0;i<24;++i) {
        expected[i]=(uint8_t)(i*7);
        region[DMA_OFF_TX_RING+(uint32_t)(start+i)%DMA_RING_CAP]=expected[i];
    }
    volatile glh_flag cancel=0; glh_dma d;
    assert(glh_dma_open_local(&d,region,&cancel)==0);
    uint32_t value=123;
    assert(glh_dma_mem_write(&d,0,&value,4)==-GLH_EPERM);
    assert(glh_dma_mem_write(&d,DMA_OFF_TX_RING,&value,4)==-GLH_EPERM);
    assert(glh_dma_mem_write(&d,DMA_OFF_ATTACHED,&value,8)==-GLH_EPERM);
    assert(glh_dma_mem_read(&d,DMA_REGION_BYTES-1,&value,4)==-GLH_EINVAL);
    assert(glh_dma_mem_write(&d,DMA_REGION_BYTES-1,&value,4)==-GLH_EINVAL);
    assert(glh_dma_read(&d,actual,24)==24 && !memcmp(actual,expected,24));
    assert(d.tx_tail==16 && rd_u32(region+DMA_OFF_TX_TAIL)==16);
    assert(rd_u32(region+DMA_OFF_TX_TAIL+4)==~16u);
    assert(glh_dma_write(&d,expected,24)==24);
    assert(d.rx_head==16 && rd_u32(region+DMA_OFF_RX_HEAD+4)==~16u);
    for(unsigned i=0;i<24;++i)
        assert(region[DMA_OFF_RX_RING+(uint32_t)(start+i)%DMA_RING_CAP]==expected[i]);
    cursor(region,DMA_OFF_TX_HEAD,16+DMA_RING_CAP+1);
    assert(glh_dma_read(&d,actual,1)==-1 && d.last_error==GLH_EPROTO);
    glh_dma_signal_stop(&d); assert(rd_u32(region+DMA_OFF_STOP)==1);
    glh_dma_close(&d); free(region);
    puts("LINUX_DMA_BOUNDS_AND_WRAP_PASS"); return 0;
}
