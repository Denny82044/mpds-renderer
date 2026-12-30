#pragma once
struct pcap; struct pcap_addr;
typedef struct pcap_if { struct pcap_if *next; char *name; char *description; struct pcap_addr *addresses; unsigned flags; } pcap_if_t;
struct pcap_pkthdr { struct { long tv_sec, tv_usec; } ts; unsigned caplen, len; };
typedef void (*pcap_handler)(unsigned char*, const struct pcap_pkthdr*, const unsigned char*);
