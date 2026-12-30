// Things the core expects a desktop frontend to provide, or that a phone does not need
#include <pcap.h>
#include "NDSSystem.h"
#include "frontend/interface/interface.h"

TieredRegion hooked_regions[HOOK_COUNT];
std::map<unsigned int, memory_cb_fnc> hooks[HOOK_COUNT];

// no local network play
extern "C" {
void pcap_breakloop(pcap*) {}
void pcap_close(pcap*) {}
int pcap_dispatch(pcap*, int, pcap_handler, unsigned char*) { return 0; }
int pcap_findalldevs(pcap_if_t**, char*) { return -1; }
void pcap_freealldevs(pcap_if_t*) {}
pcap* pcap_open_live(const char*, int, int, int, char*) { return 0; }
int pcap_sendpacket(pcap*, const unsigned char*, int) { return -1; }
int pcap_setnonblock(pcap*, int, char*) { return -1; }
}
