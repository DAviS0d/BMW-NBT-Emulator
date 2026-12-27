/* © 2026 davisod & JEtsKi
 * Map only the validated guest allocation from an owned QEMU RAM backing file.
 * Config: decimal PID, hexadecimal RAM bytes/start ticks, absolute backing path.
 * The runner creates the backing file mode 0600 and launches both children.
 */
static unsigned long long process_ticks(unsigned pid) {
    char path[64], line[4096]; snprintf(path,sizeof path,"/proc/%u/stat",pid);
    FILE *f=fopen(path,"r"); if (!f) return 0;
    char *ok=fgets(line,sizeof line,f); fclose(f); if (!ok) return 0;
    char *p=strrchr(line,')'); if (!p) return 0; p+=2;
    /* p begins field 3; starttime is field 22. */
    for (int field=3; field<22; ++field) { p=strchr(p,' '); if (!p) return 0; ++p; }
    return strtoull(p,NULL,10);
}
int glh_dma_attach(glh_dma *d, const uint8_t payload[28], const char *config_path, volatile LONG *cancel) {
    memset(d,0,sizeof *d); d->cancel=cancel; glh_idle_init(&d->idle);
    if (!config_path || !*config_path) return -1;
    char backing[PATH_MAX]={0}; unsigned pid=0;
    unsigned long long ram=0,ticks=0;
    for (int attempt=0; attempt<1000; ++attempt) {
        if (cancel && __atomic_load_n(cancel,__ATOMIC_ACQUIRE)) return -1;
        FILE *f=fopen(config_path,"r"); int fields=0;
        if (f) { fields=fscanf(f,"%u %llx %llx %4095[^\n]",&pid,&ram,&ticks,backing); fclose(f); }
        if (fields==4) break;
        struct timespec delay={0,5000000}; nanosleep(&delay,NULL);
    }
    uint32_t phys=rd_u32(payload),length=rd_u32(payload+4),version=rd_u32(payload+8);
    if (!pid || !ticks || backing[0]!='/' || ram!=0x20000000ull || version!=2 || length!=DMA_REGION_BYTES ||
        phys<0x100000u || (phys&4095u) || (uint64_t)phys+length>ram) return -1;
    if (process_ticks(pid)!=ticks) return -1;
    char executable[PATH_MAX],procpath[64]; snprintf(procpath,sizeof procpath,"/proc/%u/exe",pid);
    ssize_t n=readlink(procpath,executable,sizeof executable-1); if (n<0) return -1;
    executable[n]=0; const char *base=strrchr(executable,'/');
    if (!base || strcmp(base+1,"qemu-system-x86_64")) return -1;
    int fd=open(backing,O_RDWR|O_NOFOLLOW|O_CLOEXEC); if (fd<0) return -1;
    struct stat st;
    if (fstat(fd,&st) || !S_ISREG(st.st_mode) || st.st_uid!=getuid() ||
        (st.st_mode&077)!=0 || (uint64_t)st.st_size!=ram) { close(fd); return -1; }
    /* Confirm QEMU has this exact inode mapped, not just a matching path. */
    snprintf(procpath,sizeof procpath,"/proc/%u/maps",pid);
    FILE *maps=fopen(procpath,"r"); int mapped=0; char line[8192];
    if (maps) {
        while (fgets(line,sizeof line,maps)) {
            unsigned long long begin,end,offset,inode; unsigned major,minor; char perms[5];
            if (sscanf(line,"%llx-%llx %4s %llx %x:%x %llu",&begin,&end,perms,&offset,&major,&minor,&inode)==7 &&
                inode==(unsigned long long)st.st_ino && offset==0 && end-begin==ram &&
                perms[0]=='r' && perms[1]=='w' && perms[3]=='s' && strstr(line,backing)) mapped=1;
        }
        fclose(maps);
    }
    if (!mapped) { close(fd); return -1; }
    d->mapping=mmap(NULL,length,PROT_READ|PROT_WRITE,MAP_SHARED,fd,phys); close(fd);
    if (d->mapping==MAP_FAILED) { d->mapping=NULL; return -1; }
    d->mapping_size=length; d->remote=d->mapping; d->pid=pid; d->phys=phys;
    uint8_t header[44];
    if (glh_dma_mem_read(d,0,header,sizeof header) || memcmp(header,"NBT_DMA_RING_V2\0",16) ||
        rd_u32(header+16)!=version || rd_u32(header+20)!=length || rd_u32(header+24)!=DMA_RING_CAP ||
        memcmp(header+28,payload+12,16)) goto fail;
    uint32_t attached=1;
    if (glh_dma_mem_read(d,DMA_OFF_ATTACHED,&attached,4) || attached) goto fail;
    const uint32_t cursors[]={DMA_OFF_TX_HEAD,DMA_OFF_TX_TAIL,DMA_OFF_RX_HEAD,DMA_OFF_RX_TAIL};
    for (unsigned i=0;i<4;++i) { uint32_t v=1; if (read_cursor(d,cursors[i],&v)!=1 || v) goto fail; }
    if (!alloc_cache(d) || process_ticks(pid)!=ticks) goto fail;
    uint32_t one=1;
    if (glh_dma_mem_write(d,DMA_OFF_ATTACHED,&one,4)) goto fail;
    glh_log("GLHOST_DMA_ATTACHED pid=%u physical=0x%x bytes=%u bounded_adapter_region=1",pid,phys,length);
    return 0;
fail:
    glh_dma_close(d); return -1;
}
