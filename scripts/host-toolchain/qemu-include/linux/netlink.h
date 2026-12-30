/* What QEMU needs and Linux 3.10 does not have. */
#include_next <linux/netlink.h>

#ifndef NETLINK_SMC
#define NETLINK_SMC 22
#endif
