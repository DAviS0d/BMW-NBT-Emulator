/* © 2026 davisod & JEtsKi
 * System clock from the PC RTC, inside the original HMI process (native profile).
 *
 * The emulator image has no rtc/date utility, so QNX starts at 1970 and the HMI
 * treats the time as invalid ("--:--"). A real NBT sets its system clock from the
 * board RTC at boot; here the RTC is QEMU's MC146818 CMOS clock, which QEMU keeps
 * at the host time (UTC by default). This is what QNX "rtc hw" does: read the
 * CMOS registers once and call clock_settime(CLOCK_REALTIME).
 */
#include "nbt_guest.h"

NBT_IMPORT int ThreadCtl(int cmd, void *data);
typedef struct { int32_t tv_sec; int32_t tv_nsec; } qnx_timespec;   /* QNX 6.5 x86: 32-bit time_t */
NBT_IMPORT int clock_settime(int clock_id, const qnx_timespec *tp);

#define QNX_NTO_TCTL_IO    1   /* sys/neutrino.h (OpenQNX) */
#define QNX_CLOCK_REALTIME 0

static inline void outb(uint16_t port, uint8_t v) { __asm__ __volatile__("outb %0, %1" :: "a"(v), "Nd"(port)); }
static inline uint8_t inb(uint16_t port) { uint8_t v; __asm__ __volatile__("inb %1, %0" : "=a"(v) : "Nd"(port)); return v; }

static uint8_t cmos(uint8_t reg) { outb(0x70, reg); return inb(0x71); }
static int bcd(int v) { return (v & 15) + (v >> 4) * 10; }

static int32_t days_from_civil(int y, int m, int d)
{
    y -= m <= 2;
    int era = (y >= 0 ? y : y - 399) / 400;
    int yoe = y - era * 400;
    int doy = (153 * (m + (m > 2 ? -3 : 9)) + 2) / 5 + d - 1;
    int doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
    return era * 146097 + doe - 719468;
}

__attribute__((constructor)) static void nbt_clock_from_rtc(void)
{
    if (ThreadCtl(QNX_NTO_TCTL_IO, 0) == -1) {
        NBT_LOG("NBT_RTC_CLOCK io privilege failed errno=%d\n", nbt_errno());
        return;
    }
    uint8_t s, mi, h, d, mo, y, c, s2;
    int tries = 0;
    do {                                   /* consistent read outside an update cycle */
        for (int spin = 0; (cmos(0x0A) & 0x80) && spin < 100000; spin++) {}
        s = cmos(0x00); mi = cmos(0x02); h = cmos(0x04);
        d = cmos(0x07); mo = cmos(0x08); y = cmos(0x09); c = cmos(0x32);
        s2 = cmos(0x00);
    } while (s != s2 && ++tries < 5);
    uint8_t b = cmos(0x0B);
    int pm = !(b & 0x02) && (h & 0x80);
    h &= 0x7F;
    if (!(b & 0x04)) {
        s = bcd(s); mi = bcd(mi); h = bcd(h); d = bcd(d); mo = bcd(mo); y = bcd(y); c = bcd(c);
    }
    if (pm) h = (h % 12) + 12;
    int year = (c >= 19 && c <= 21 ? c : 20) * 100 + y;
    if (year < 2000 || mo < 1 || mo > 12 || d < 1 || d > 31 || h > 23 || mi > 59 || s > 59) {
        NBT_LOG("NBT_RTC_CLOCK invalid rtc %d-%d-%d %d:%d:%d\n", year, mo, d, h, mi, s);
        return;
    }
    qnx_timespec ts = { days_from_civil(year, mo, d) * 86400 + h * 3600 + mi * 60 + s, 0 };
    int rc = clock_settime(QNX_CLOCK_REALTIME, &ts);
    NBT_LOG("NBT_RTC_CLOCK %04d-%02d-%02d %02d:%02d:%02d UTC rc=%d\n", year, mo, d, h, mi, s, rc);
}
