/* Before glibc 2.19, getauxval does not set errno when there is no entry.
   QEMU then takes file descriptor 0 for the program to run. */
#ifndef COMPAT_SYS_AUXV_H
#define COMPAT_SYS_AUXV_H
#include_next <sys/auxv.h>
#include <errno.h>

static inline unsigned long compat_getauxval(unsigned long type)
{
    unsigned long value = getauxval(type);
    if (value == 0) {
        errno = ENOENT;
    }
    return value;
}
#define getauxval compat_getauxval
#endif
