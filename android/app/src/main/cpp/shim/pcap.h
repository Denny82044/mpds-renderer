#pragma once
struct pcap; struct pcap_addr;
typedef struct pcap_if { struct pcap_if *next; char *name; char *description; struct pcap_addr *addresses; unsigned flags; } pcap_if_t;
struct pcap_pkthdr { struct { long tv_sec, tv_usec; } ts; unsigned caplen, len; };
typedef void (*pcap_handler)(unsigned char*, const struct pcap_pkthdr*, const unsigned char*);
typedef struct pcap pcap_t;
#define PCAP_ERRBUF_SIZE 256
#ifdef __cplusplus
extern "C" {
#endif
void pcap_breakloop(pcap_t*); void pcap_close(pcap_t*);
int pcap_dispatch(pcap_t*, int, pcap_handler, unsigned char*);
int pcap_findalldevs(pcap_if_t**, char*); void pcap_freealldevs(pcap_if_t*);
pcap_t* pcap_open_live(const char*, int, int, int, char*);
int pcap_sendpacket(pcap_t*, const unsigned char*, int);
int pcap_setnonblock(pcap_t*, int, char*);
#ifdef __cplusplus
}
#endif
