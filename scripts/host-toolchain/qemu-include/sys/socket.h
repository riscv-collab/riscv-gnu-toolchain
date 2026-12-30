/* What QEMU needs and glibc 2.17 does not have. */
#include_next <sys/socket.h>

#ifndef SOL_ALG
#define SOL_ALG 279
#endif
